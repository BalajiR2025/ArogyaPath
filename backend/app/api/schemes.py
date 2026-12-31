"""Scheme eligibility, RAG Q&A, document checklist, and PDF card endpoints."""

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.core.database import get_db
from app.core.security import bearer_scheme, decode_access_token
from app.llm.base import LLMProvider
from app.llm.redaction import redact_pii
from app.llm.router import TaskScopedLLMProvider
from app.schemes.card import generate_scheme_card_pdf
from app.schemes.eligibility import (
    HouseholdProfile,
    SchemeAudience,
    SchemeRuleSpec,
    SchemeSector,
    evaluate_all_schemes,
    load_private_schemes,
    load_scheme_rules,
)
from app.schemes.embeddings import (
    EmbeddingBackend,
    HashingEmbeddingBackend,
    get_embedding_backend,
)
from app.schemes.indexer import ChunkRecord, load_saved_index, verify_index_compatibility
from app.schemes.rag import SchemeAskResponse, answer_scheme_question
from app.schemas.scheme import (
    SchemeAskFeedbackRequest,
    SchemeAskRequest,
    SchemeCatalogItem,
    SchemeCatalogResponse,
    SchemeChecklistResponse,
    SchemeEligibilityResponse,
)

router = APIRouter(prefix="/schemes", tags=["schemes"])


def _resolve_actor(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> tuple[str, str]:
    """Identify caller for audit logging without blocking anonymous public scheme queries."""
    if credentials and credentials.scheme.lower() == "bearer":
        settings: Settings = request.app.state.settings
        try:
            principal = decode_access_token(
                credentials.credentials,
                secret=settings.jwt_secret,
                algorithm=settings.jwt_algorithm,
            )
            return principal.subject_id, principal.role.value
        except Exception:
            pass
    return "anonymous", "anonymous"


def _get_scheme_rules(request: Request) -> list[SchemeRuleSpec]:
    override = getattr(request.app.state, "scheme_rules", None)
    return override if override is not None else load_scheme_rules()


def _find_scheme(request: Request, scheme_id: str) -> SchemeRuleSpec:
    for spec in _get_scheme_rules(request):
        if spec.id == scheme_id:
            return spec
    raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Scheme not found")


@router.get("/catalog", response_model=SchemeCatalogResponse)
def get_schemes_catalog(
    request: Request,
    sector: Literal["all", "government", "private"] = Query(default="all"),
    audience: SchemeAudience | None = Query(default=None),
) -> SchemeCatalogResponse:
    """List factual government and private health schemes/programmes with filters."""
    items: list[SchemeCatalogItem] = []

    if sector in ("all", "government"):
        for spec in _get_scheme_rules(request):
            if spec.status == "retired":
                continue
            gov_sub = spec.scheme_sub_type or spec.level
            items.append(
                SchemeCatalogItem(
                    id=spec.id,
                    name=spec.name,
                    name_ta=spec.name_ta,
                    scheme_sector="government",
                    scheme_sub_type=gov_sub,
                    provider=(
                        "Government of Tamil Nadu"
                        if spec.level == "state"
                        else "Government of India"
                    ),
                    who_is_it_for=spec.who_is_it_for,
                    what_it_covers=(
                        "Cashless inpatient hospitalisation / financial health protection per official scheme guidelines."
                    ),
                    what_it_covers_ta=(
                        "அரசு வழிகாட்டுதல்களின்படி கட்டணமில்லா உள்நோயாளி சிகிச்சை / நிதி உதவி."
                    ),
                    cover_range="As per official government norms",
                    eligibility="Checked via official criteria wizard",
                    waiting_periods="None for eligible beneficiaries",
                    exclusions="As per official government scheme guidelines",
                    documents_required=spec.documents_required,
                    brochure_url=spec.source_url if spec.source_url != "TO VERIFY" else None,
                    source_url=spec.source_url,
                    last_verified=spec.last_verified,
                )
            )

    if sector in ("all", "private"):
        for priv in load_private_schemes():
            items.append(
                SchemeCatalogItem(
                    id=priv.id,
                    name=priv.name,
                    name_ta=priv.name_ta,
                    scheme_sector="private",
                    scheme_sub_type=priv.scheme_sub_type,
                    provider=priv.provider,
                    who_is_it_for=priv.who_is_it_for,
                    what_it_covers=priv.what_it_covers,
                    what_it_covers_ta=priv.what_it_covers_ta,
                    cover_range=priv.cover_range,
                    eligibility=priv.eligibility,
                    waiting_periods=priv.waiting_periods,
                    exclusions=priv.exclusions,
                    documents_required=priv.documents_required,
                    brochure_url=priv.brochure_url,
                    source_url=priv.source_url,
                    last_verified=priv.last_verified,
                )
            )

    if audience is not None:
        items = [it for it in items if audience in it.who_is_it_for]

    return SchemeCatalogResponse(items=items)


@router.post("/eligibility", response_model=SchemeEligibilityResponse)
def check_scheme_eligibility(
    profile: HouseholdProfile,
    request: Request,
    actor_info: tuple[str, str] = Depends(_resolve_actor),
    db: Session = Depends(get_db),
) -> SchemeEligibilityResponse:
    """Deterministically evaluate household eligibility across all active schemes."""
    rules = _get_scheme_rules(request)
    verdicts = evaluate_all_schemes(profile, rules=rules)

    actor_id, actor_role = actor_info
    AuditRepository(db).log(
        actor=actor_id,
        actor_role=actor_role,
        action="schemes.eligibility_checked",
        payload={
            "scheme_ids": [v.scheme_id for v in verdicts],
            "statuses": {v.scheme_id: v.status for v in verdicts},
        },
        commit=True,
    )
    return SchemeEligibilityResponse(results=verdicts)


@router.post("/ask", response_model=SchemeAskResponse)
def ask_scheme_question(
    body: SchemeAskRequest,
    request: Request,
    actor_info: tuple[str, str] = Depends(_resolve_actor),
    db: Session = Depends(get_db),
) -> SchemeAskResponse:
    """Answer a Tamil or English scheme question using grounded hybrid RAG."""
    settings: Settings = request.app.state.settings
    raw_llm: LLMProvider | None = getattr(request.app.state, "llm_provider", None)
    llm_provider: LLMProvider | None = (
        TaskScopedLLMProvider(raw_llm, task_type="rag") if raw_llm is not None else None
    )

    scheme_index_tuple: tuple[object, list[ChunkRecord]] | None = getattr(
        request.app.state, "scheme_index_data", None
    )
    if scheme_index_tuple is None:
        index_dir = Path(settings.schemes_index_dir)
        try:
            scheme_index_tuple = load_saved_index(index_dir)
            request.app.state.scheme_index_data = scheme_index_tuple
        except FileNotFoundError:
            scheme_index_tuple = None

    if scheme_index_tuple is None:
        resp = SchemeAskResponse(
            answer=(
                f"Official scheme index is not built yet. Please contact the scheme helpline: {settings.schemes_helpline}"
                if body.language == "en"
                else f"அதிகாரப்பூர்வ திட்ட ஆவண அட்டவணை இன்னும் உருவாக்கப்படவில்லை. உதவிக்கு: {settings.schemes_helpline}"
            ),
            language=body.language,
            refused=True,
            helpline=settings.schemes_helpline,
            best_similarity=0.0,
            citations=[],
            used_chunk_ids=[],
        )
    else:
        faiss_idx, records = scheme_index_tuple
        semantic_available = bool(
            getattr(request.app.state, "semantic_search_available", True)
        )
        backend: EmbeddingBackend | None = getattr(
            request.app.state, "scheme_embedding_backend", None
        )
        if backend is None and semantic_available:
            if getattr(faiss_idx, "d", None) == 256:
                backend = HashingEmbeddingBackend(dimension=256)
            else:
                try:
                    api_keys = [
                        k
                        for k in (
                            settings.gemini_api_key,
                            settings.gemini_api_key_2,
                            settings.gemini_api_key_3,
                            settings.gemini_api_key_4,
                            settings.gemini_api_key_5,
                        )
                        if k and "replace-with" not in k
                    ]
                    candidate = get_embedding_backend(
                        settings.embedding_backend, api_keys=api_keys
                    )
                    index_dir = Path(settings.schemes_index_dir)
                    if (index_dir / "index_meta.json").exists():
                        ok, reason = verify_index_compatibility(index_dir, candidate)
                        if not ok:
                            semantic_available = False
                            request.app.state.semantic_search_available = False
                            request.app.state.semantic_search_error = reason
                        else:
                            backend = candidate
                    else:
                        backend = candidate
                except Exception as exc:
                    semantic_available = False
                    request.app.state.semantic_search_available = False
                    request.app.state.semantic_search_error = str(exc)
            if backend is not None:
                request.app.state.scheme_embedding_backend = backend

        resp = answer_scheme_question(
            body.question,
            language=body.language,
            scheme_code=body.scheme_code,
            faiss_index=faiss_idx,  # type: ignore[arg-type]
            records=records,
            embedding_backend=backend,
            llm_provider=llm_provider,
            similarity_threshold=settings.schemes_similarity_threshold,
            helpline=settings.schemes_helpline,
            timeout=settings.llm_timeout_seconds,
            extractive_fallback=True,
            use_reranker=settings.schemes_reranker_enabled,
            semantic_available=semantic_available,
        )

    actor_id, actor_role = actor_info
    payload: dict[str, object] = {
        "language": body.language,
        "scheme_code": body.scheme_code,
        "refused": resp.refused,
        "best_similarity": resp.best_similarity,
        "used_chunk_ids": resp.used_chunk_ids,
    }
    if resp.refused:
        payload["question_redacted"] = redact_pii(body.question)[:300]
    AuditRepository(db).log(
        actor=actor_id,
        actor_role=actor_role,
        action="schemes.question_asked",
        payload=payload,
        commit=True,
    )
    return resp


@router.post("/ask/feedback", status_code=status.HTTP_204_NO_CONTENT)
def submit_scheme_ask_feedback(
    body: SchemeAskFeedbackRequest,
    actor_info: tuple[str, str] = Depends(_resolve_actor),
    db: Session = Depends(get_db),
) -> Response:
    """Record anonymous helpfulness feedback for a scheme Q&A response."""
    actor_id, actor_role = actor_info
    AuditRepository(db).log(
        actor=actor_id,
        actor_role=actor_role,
        action="schemes.question_feedback",
        payload={
            "question_redacted": redact_pii(body.question)[:300],
            "helpful": body.helpful,
            "scheme_code": body.scheme_code,
        },
        commit=True,
    )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get("/{scheme_id}/checklist", response_model=SchemeChecklistResponse)
def get_scheme_checklist(
    scheme_id: str,
    request: Request,
    actor_info: tuple[str, str] = Depends(_resolve_actor),
    db: Session = Depends(get_db),
) -> SchemeChecklistResponse:
    """Return required documents, application instructions, and verification metadata."""
    spec = _find_scheme(request, scheme_id)
    actor_id, actor_role = actor_info
    AuditRepository(db).log(
        actor=actor_id,
        actor_role=actor_role,
        action="schemes.checklist_viewed",
        payload={"scheme_id": spec.id},
        commit=True,
    )
    return SchemeChecklistResponse(
        scheme_id=spec.id,
        scheme_name=spec.name,
        scheme_name_ta=spec.name_ta,
        level=spec.level,
        documents_required=spec.documents_required,
        how_to_apply=spec.how_to_apply,
        source_url=spec.source_url,
        last_verified=spec.last_verified,
        status=spec.status,
    )


@router.get("/{scheme_id}/card.pdf")
def get_scheme_card_pdf(
    scheme_id: str,
    request: Request,
    lang: Literal["en", "ta"] = Query(default="en"),
    actor_info: tuple[str, str] = Depends(_resolve_actor),
    db: Session = Depends(get_db),
) -> Response:
    """Generate a one-page printable Tamil/English readiness card PDF with QR code."""
    spec = _find_scheme(request, scheme_id)
    pdf_bytes = generate_scheme_card_pdf(spec, language=lang)

    actor_id, actor_role = actor_info
    AuditRepository(db).log(
        actor=actor_id,
        actor_role=actor_role,
        action="schemes.card_generated",
        payload={"scheme_id": spec.id, "language": lang},
        commit=True,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{spec.id}_card_{lang}.pdf"'},
    )
