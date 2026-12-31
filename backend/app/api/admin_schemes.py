"""Admin endpoints for uploading official scheme documents and rebuilding FAISS index."""

from datetime import datetime, timezone
import json
from pathlib import Path
import re

from fastapi import APIRouter, Body, Depends, File, Form, HTTPException, Request, UploadFile, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session
import yaml

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.core.database import get_db
from app.core.security import Principal, Role, require_roles
from app.models.auth import AuditLog
from app.models.scheme import Scheme, SchemeChunk
from app.schemes.eligibility import load_scheme_rules, verify_scheme_rule_yaml
from app.schemes.embeddings import EmbeddingBackend, get_sentence_transformer_backend
from app.schemes.indexer import (
    DEFAULT_CORPUS_DIR,
    build_scheme_index,
    load_corpus_manifest,
    load_saved_index,
)
from app.schemas.admin import SchemeDocSummaryResponse

router = APIRouter(prefix="/admin/schemes", tags=["admin-schemes"])

ALLOWED_DOC_EXTS = {".pdf", ".txt", ".md"}
SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._\-]")


@router.get("/docs", response_model=list[SchemeDocSummaryResponse])
def list_scheme_documents(
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> list[SchemeDocSummaryResponse]:
    """List indexed official scheme documents and chunk counts."""
    stmt = (
        select(
            Scheme.code,
            SchemeChunk.doc_title,
            SchemeChunk.source_url,
            func.max(SchemeChunk.last_verified),
            func.count(SchemeChunk.id),
        )
        .join(Scheme, Scheme.id == SchemeChunk.scheme_id)
        .group_by(Scheme.code, SchemeChunk.doc_title, SchemeChunk.source_url)
        .order_by(Scheme.code.asc(), SchemeChunk.doc_title.asc())
    )
    rows = db.execute(stmt).all()
    return [
        SchemeDocSummaryResponse(
            scheme_code=r[0],
            doc_title=r[1],
            source_url=r[2],
            last_verified=r[3],
            chunk_count=int(r[4]),
        )
        for r in rows
    ]


@router.post("/docs", response_model=SchemeDocSummaryResponse, status_code=status.HTTP_201_CREATED)
async def upload_scheme_document(
    request: Request,
    file: UploadFile = File(...),
    scheme_code: str = Form(..., min_length=1, max_length=64),
    doc_title: str = Form(..., min_length=1, max_length=200),
    source_url: str = Form(..., min_length=1, max_length=512),
    scheme_name: str = Form(default=""),
    language: str = Form(default="en"),
    last_verified: str = Form(default=""),
    principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> SchemeDocSummaryResponse:
    """Upload a scheme PDF/text, record source_url & date, and rebuild the FAISS index."""
    raw_name = Path(file.filename or "document.txt").name
    suffix = Path(raw_name).suffix.lower()
    if suffix not in ALLOWED_DOC_EXTS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported file type '{suffix}'; expected .pdf, .txt, or .md",
        )

    safe_name = SAFE_FILENAME_RE.sub("_", raw_name)
    verified_dt = (
        datetime.fromisoformat(last_verified.replace("Z", "+00:00"))
        if last_verified.strip()
        else datetime.now(timezone.utc)
    )
    if verified_dt.tzinfo is None:
        verified_dt = verified_dt.replace(tzinfo=timezone.utc)

    settings: Settings = request.app.state.settings
    corpus_dir = Path(getattr(request.app.state, "scheme_corpus_dir", DEFAULT_CORPUS_DIR))
    index_dir = Path(settings.schemes_index_dir)
    corpus_dir.mkdir(parents=True, exist_ok=True)

    dest_path = corpus_dir / safe_name
    content_bytes = await file.read()
    if not content_bytes:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Uploaded file is empty",
        )
    dest_path.write_bytes(content_bytes)

    manifest = load_corpus_manifest(corpus_dir)
    docs = [d.model_dump(mode="json") for d in manifest.documents if d.filename != safe_name]
    docs.append(
        {
            "filename": safe_name,
            "scheme_code": scheme_code.strip().lower(),
            "scheme_name": scheme_name.strip() or scheme_code.strip().upper(),
            "scheme_level": "state",
            "language": language.strip() or "en",
            "doc_title": doc_title.strip(),
            "source_url": source_url.strip(),
            "last_verified": verified_dt.isoformat(),
        }
    )
    (corpus_dir / "manifest.yaml").write_text(
        yaml.safe_dump({"documents": docs}, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )

    backend: EmbeddingBackend | None = getattr(request.app.state, "scheme_embedding_backend", None)
    if backend is None:
        backend = get_sentence_transformer_backend(settings.schemes_embedding_model)
        request.app.state.scheme_embedding_backend = backend

    total_chunks = build_scheme_index(
        db,
        corpus_dir=corpus_dir,
        index_dir=index_dir,
        embedding_backend=backend,
    )
    request.app.state.scheme_index_data = load_saved_index(index_dir)

    doc_chunks = db.execute(
        select(func.count(SchemeChunk.id)).where(SchemeChunk.doc_title == doc_title.strip())
    ).scalar_one()

    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.scheme_doc_uploaded",
        payload={
            "filename": safe_name,
            "scheme_code": scheme_code.strip().lower(),
            "doc_title": doc_title.strip(),
            "source_url": source_url.strip(),
            "last_verified": verified_dt.isoformat(),
            "total_index_chunks": total_chunks,
        },
        commit=True,
    )

    return SchemeDocSummaryResponse(
        scheme_code=scheme_code.strip().lower(),
        doc_title=doc_title.strip(),
        source_url=source_url.strip(),
        last_verified=verified_dt,
        chunk_count=int(doc_chunks),
    )


@router.get("/refused-questions")
def list_refused_scheme_questions(
    limit: int = 100,
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> list[dict[str, object]]:
    """List anonymised refused scheme questions so admins can expand the corpus."""
    rows = (
        db.execute(
            select(AuditLog)
            .where(AuditLog.action == "schemes.question_asked")
            .order_by(AuditLog.created_at.desc())
            .limit(max(1, min(limit * 3, 500)))
        )
        .scalars()
        .all()
    )
    out: list[dict[str, object]] = []
    for row in rows:
        try:
            payload = json.loads(row.payload_json) if isinstance(row.payload_json, str) else (row.payload_json or {})
        except Exception:
            payload = {}
        if not payload.get("refused"):
            continue
        out.append(
            {
                "id": str(row.id),
                "question": payload.get("question_redacted") or "(redacted)",
                "language": payload.get("language", "en"),
                "scheme_code": payload.get("scheme_code"),
                "best_similarity": payload.get("best_similarity", 0.0),
                "timestamp": row.created_at.isoformat() if row.created_at else "",
            }
        )
        if len(out) >= limit:
            break
    return out


class VerifySchemeRuleBody(BaseModel):
    source_url: str | None = None


@router.get("/rules")
def list_scheme_rules_admin(
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
) -> list[dict[str, object]]:
    """List all scheme eligibility YAML rules with draft/approved verification status and proposals."""
    load_scheme_rules.cache_clear()
    return [
        {
            "scheme_id": r.id,
            "name": r.name,
            "level": r.level,
            "source_url": r.source_url,
            "last_verified": r.last_verified,
            "proposed_source_url": r.proposed_source_url,
            "proposed_quote": r.proposed_quote,
            "proposed_on": r.proposed_on,
            "rule_status": r.status,
            "verified_by": r.verified_by,
            "verified_at": r.verified_at,
        }
        for r in load_scheme_rules()
    ]


@router.post("/rules/{scheme_id}/verify")
def verify_scheme_rule(
    scheme_id: str,
    body: VerifySchemeRuleBody | None = Body(default=None),
    principal: Principal = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Mark a scheme eligibility YAML rule as Verified (approved) and audit-log."""
    try:
        spec = verify_scheme_rule_yaml(
            scheme_id,
            verified_by=principal.subject_id,
            source_url=body.source_url if body else None,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.scheme_rule_verified",
        payload={
            "scheme_id": spec.id,
            "source_url": spec.source_url,
            "last_verified": spec.last_verified,
            "verified_by": spec.verified_by,
            "verified_at": spec.verified_at,
        },
    )
    db.commit()
    return {
        "scheme_id": spec.id,
        "source_url": spec.source_url,
        "last_verified": spec.last_verified,
        "rule_status": spec.status,
        "verified_by": spec.verified_by,
        "verified_at": spec.verified_at,
    }
