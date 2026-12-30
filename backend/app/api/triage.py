"""Consent-gated triage API endpoints."""

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.consent import require_consent
from app.core.database import get_db
from app.core.security import Principal, Role
from app.models.triage import TriageSession
from app.schemas.triage import (
    TriageAnswerRequest,
    TriageResultResponse,
    TriageRouteRequest,
    TriageRouteResponse,
    TriageStartRequest,
)
from app.triage.intent_router import classify_first_message
from app.triage.service import TriageService, resolve_allow_draft_rules

router = APIRouter(prefix="/triage", tags=["triage"])


def _get_triage_service(request: Request) -> TriageService:
    """Build a TriageService wired to the app's configured LLMProvider and draft rule mode."""
    settings: Settings = request.app.state.settings
    llm_provider = getattr(request.app.state, "llm_provider", None)
    return TriageService(
        llm_provider=llm_provider,
        timeout_seconds=settings.llm_timeout_seconds,
        allow_draft_rules=resolve_allow_draft_rules(settings),
        max_questions=settings.triage_max_questions,
    )


def _get_authorized_session(
    session_id: str,
    *,
    principal: Principal,
    db: Session,
) -> TriageSession:
    """Fetch a TriageSession and enforce caller ownership (or admin/clinician access)."""
    session = db.get(TriageSession, session_id)
    if session is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Triage session not found")
    if (
        session.subject_id != principal.subject_id
        and principal.role not in {Role.ADMIN, Role.CLINICIAN}
    ):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this triage session",
        )
    return session


@router.post("/sessions")
def create_triage_session_stub(
    _principal: Principal = Depends(require_consent()),
) -> dict[str, str]:
    """Consent-gate stub preserved for backwards compatibility."""
    raise HTTPException(
        status_code=status.HTTP_501_NOT_IMPLEMENTED,
        detail="Use POST /triage/start to begin a triage session",
    )


@router.post("/start", response_model=TriageResultResponse, status_code=status.HTTP_201_CREATED)
def start_triage(
    body: TriageStartRequest,
    request: Request,
    principal: Principal = Depends(require_consent()),
    db: Session = Depends(get_db),
) -> TriageResultResponse:
    """Run keyword short-circuit, normalise, extract, rules, questions, and escalate check."""
    service = _get_triage_service(request)
    return service.start_session(db, principal=principal, payload=body)


@router.post("/route", response_model=TriageRouteResponse)
def route_first_message(body: TriageRouteRequest) -> TriageRouteResponse:
    """Classify the user's first message safely (symptom, scheme, hospital, general info, other)."""
    res = classify_first_message(body.text)
    return TriageRouteResponse(
        intent=res.intent,
        target_route=res.target_route,
        neutral_reply_en=res.neutral_reply_en,
        neutral_reply_ta=res.neutral_reply_ta,
        matched_cues=res.matched_cues,
    )


@router.post("/{session_id}/answer", response_model=TriageResultResponse)
def answer_triage_questions(
    session_id: str,
    body: TriageAnswerRequest,
    request: Request,
    principal: Principal = Depends(require_consent()),
    db: Session = Depends(get_db),
) -> TriageResultResponse:
    """Record chip or free-text clarifying answers and recompute triage result."""
    session = _get_authorized_session(session_id, principal=principal, db=db)
    service = _get_triage_service(request)
    return service.answer_questions(db, session=session, principal=principal, payload=body)


@router.post("/{session_id}/undo", response_model=TriageResultResponse)
def undo_last_triage_answer(
    session_id: str,
    request: Request,
    principal: Principal = Depends(require_consent()),
    db: Session = Depends(get_db),
) -> TriageResultResponse:
    """Undo the most recent clarifying answer and recompute triage result."""
    session = _get_authorized_session(session_id, principal=principal, db=db)
    service = _get_triage_service(request)
    return service.undo_last_answer(db, session=session, principal=principal)


@router.get("/{session_id}/result", response_model=TriageResultResponse)
def get_triage_result(
    session_id: str,
    principal: Principal = Depends(require_consent()),
    db: Session = Depends(get_db),
) -> TriageResultResponse:
    """Return the persisted triage result, rule IDs/versions, and audit metadata."""
    session = _get_authorized_session(session_id, principal=principal, db=db)
    return TriageService().get_result(db, session=session)
