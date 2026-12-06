"""Case timeline, pathway transition steps, and printable referral slip endpoints."""

from datetime import datetime, timedelta, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.core.database import get_db
from app.core.security import Principal, Role, bearer_scheme, decode_access_token, get_current_principal
from app.models.facility import Facility
from app.models.pathway import PathwayStep, Reminder
from app.models.triage import Case, TriageSession
from app.pathway.reminders import schedule_scheme_document_reminder
from app.pathway.slip import (
    create_timeline_share_token,
    generate_referral_slip_pdf,
    verify_timeline_share_token,
)
from app.pathway.state_machine import (
    ALLOWED_TRANSITIONS,
    CaseState,
    InvalidTransitionError,
    advance_case_state,
    decode_step_metadata,
)
from app.schemes.eligibility import load_scheme_rules
from app.schemas.pathway import (
    CaseTimelineResponse,
    FacilityBrief,
    PathwayStepCreateRequest,
    PathwayStepResponse,
    ReminderResponse,
)

router = APIRouter(prefix="/cases", tags=["pathway"])


def _authorize_case_read(
    case_id: str,
    *,
    request: Request,
    db: Session,
    credentials: HTTPAuthorizationCredentials | None,
    share_token: str | None,
) -> Case:
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    settings: Settings = request.app.state.settings
    if share_token and verify_timeline_share_token(
        share_token, case_id=case_id, secret=settings.jwt_secret
    ):
        return case

    if credentials and credentials.scheme.lower() == "bearer":
        try:
            principal = decode_access_token(
                credentials.credentials,
                secret=settings.jwt_secret,
                algorithm=settings.jwt_algorithm,
            )
            if (
                principal.subject_id in {case.subject_id, case.created_by_user_id}
                or principal.role in {Role.ASHA, Role.CLINICIAN, Role.ADMIN}
            ):
                return case
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
        except HTTPException:
            raise
        except Exception:
            pass

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Valid token or read-only share_token required",
    )


def _build_timeline(db: Session, case: Case) -> CaseTimelineResponse:
    latest_session = db.execute(
        select(TriageSession)
        .where(TriageSession.case_id == case.id)
        .order_by(TriageSession.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()

    facility_brief: FacilityBrief | None = None
    if case.recommended_facility_id:
        fac = db.get(Facility, case.recommended_facility_id)
        if fac is not None:
            facility_brief = FacilityBrief(
                id=fac.id,
                name=fac.name,
                phone=fac.phone,
                district=fac.district,
            )

    steps_rows = db.execute(
        select(PathwayStep).where(PathwayStep.case_id == case.id).order_by(PathwayStep.created_at.asc())
    ).scalars().all()

    steps: list[PathwayStepResponse] = []
    for row in steps_rows:
        meta = decode_step_metadata(row.notes)
        fac_name = meta.get("facility_name")
        fac_id = meta.get("facility_id")
        if fac_id and not fac_name:
            fac_obj = db.get(Facility, fac_id)
            if fac_obj is not None:
                fac_name = fac_obj.name
        steps.append(
            PathwayStepResponse(
                id=row.id,
                step_type=row.step_type,
                status=row.status,
                who=str(meta.get("actor_id", "system")),
                actor_role=str(meta.get("actor_role", "system")),
                facility_id=fac_id,
                facility_name=fac_name,
                note=str(meta.get("note", "")),
                completed_at=row.completed_at,
                created_at=row.created_at,
            )
        )

    rem_rows = db.execute(
        select(Reminder).where(Reminder.case_id == case.id).order_by(Reminder.due_at.asc())
    ).scalars().all()
    reminders = [
        ReminderResponse(
            id=r.id,
            due_at=r.due_at,
            channel=r.channel,
            message=r.message,
            status=r.status,
            sent_at=r.sent_at,
        )
        for r in rem_rows
    ]

    try:
        curr_state = CaseState(case.status)
        allowed_next = sorted(s.value for s in ALLOWED_TRANSITIONS.get(curr_state, frozenset()))
    except ValueError:
        allowed_next = []

    return CaseTimelineResponse(
        case_id=case.id,
        current_state=case.status,
        allowed_next_states=allowed_next,
        triage_level=case.current_triage_level,
        reasons=list(latest_session.reasons_json or []) if latest_session else [],
        recommended_facility=facility_brief,
        steps=steps,
        reminders=reminders,
    )


@router.get("/{case_id}/timeline", response_model=CaseTimelineResponse)
def get_case_timeline(
    case_id: str,
    request: Request,
    share_token: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> CaseTimelineResponse:
    """Return case pathway steps, triage summary, and follow-up reminders."""
    case = _authorize_case_read(
        case_id,
        request=request,
        db=db,
        credentials=credentials,
        share_token=share_token,
    )
    return _build_timeline(db, case)


@router.post("/{case_id}/steps", response_model=CaseTimelineResponse)
def add_case_step(
    case_id: str,
    body: PathwayStepCreateRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> CaseTimelineResponse:
    """Advance a case along the pathway state machine and return updated timeline."""
    case = db.get(Case, case_id)
    if case is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Case not found")

    if (
        principal.subject_id not in {case.subject_id, case.created_by_user_id}
        and principal.role not in {Role.ASHA, Role.CLINICIAN, Role.ADMIN}
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")

    try:
        advance_case_state(
            db,
            case=case,
            to_state=body.to_state,
            actor_id=principal.subject_id,
            actor_role=principal.role.value,
            facility_id=body.facility_id,
            facility_name=body.facility_name,
            note=body.note,
            commit=False,
        )
    except InvalidTransitionError as exc:
        db.rollback()
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if body.to_state == CaseState.CLAIM_STARTED.value and body.scheme_name:
        schedule_scheme_document_reminder(
            db,
            case_id=case.id,
            scheme_name=body.scheme_name,
            due_at=datetime.now(timezone.utc) + timedelta(days=1),
        )

    db.commit()
    db.refresh(case)
    return _build_timeline(db, case)


@router.get("/{case_id}/slip.pdf")
def get_case_referral_slip_pdf(
    case_id: str,
    request: Request,
    lang: Literal["en", "ta"] = Query(default="en"),
    share_token: str | None = Query(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> Response:
    """Render a one-page Tamil/English referral slip PDF with read-only timeline QR."""
    case = _authorize_case_read(
        case_id,
        request=request,
        db=db,
        credentials=credentials,
        share_token=share_token,
    )
    settings: Settings = request.app.state.settings
    timeline = _build_timeline(db, case)

    scheme_rules = load_scheme_rules()
    schemes_to_mention = [f"{r.name} ({r.id.upper()})" for r in scheme_rules[:3]]
    docs_checklist = [
        doc
        for r in scheme_rules[:2]
        for doc in r.documents_required
        if doc and doc != "TO VERIFY"
    ]

    ro_token = create_timeline_share_token(case_id=case.id, secret=settings.jwt_secret)
    qr_url = f"{settings.public_app_url.rstrip('/')}/?timeline={case.id}&share_token={ro_token}"

    fac = timeline.recommended_facility
    pdf_bytes = generate_referral_slip_pdf(
        case_id=case.id,
        triage_level=case.current_triage_level or "AMBER",
        case_state=case.status,
        reasons=timeline.reasons,
        facility_name=fac.name if fac else "Nearest District / Taluk Hospital",
        facility_phone=fac.phone if fac else "108",
        facility_district=fac.district if fac else None,
        schemes_to_mention=schemes_to_mention,
        documents_checklist=docs_checklist,
        timeline_qr_url=qr_url,
        language=lang,
    )

    AuditRepository(db).log(
        actor=case.subject_id,
        actor_role="system",
        action="pathway.slip_generated",
        payload={"case_id": case.id, "language": lang},
        commit=True,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="referral_slip_{case.id[:8]}.pdf"'},
    )
