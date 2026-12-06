"""Deterministic care pathway state machine and step persistence."""

from datetime import datetime, timezone
from enum import StrEnum
import json
from typing import Any

from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.models.pathway import PathwayStep
from app.models.triage import Case
from app.pathway.reminders import schedule_discharge_reminders


class CaseState(StrEnum):
    """Ordered lifecycle states for a patient care navigation case."""

    OPEN = "open"
    TRIAGED = "triaged"
    FACILITY_ADVISED = "facility_advised"
    TRANSPORT = "transport"
    ADMITTED = "admitted"
    CLAIM_STARTED = "claim_started"
    DISCHARGED = "discharged"
    FOLLOW_UP_DUE = "follow_up_due"
    CLOSED = "closed"


ALLOWED_TRANSITIONS: dict[CaseState, frozenset[CaseState]] = {
    CaseState.OPEN: frozenset({CaseState.TRIAGED}),
    CaseState.TRIAGED: frozenset(
        {CaseState.FACILITY_ADVISED, CaseState.TRANSPORT, CaseState.CLOSED}
    ),
    CaseState.FACILITY_ADVISED: frozenset(
        {CaseState.TRANSPORT, CaseState.ADMITTED, CaseState.CLOSED}
    ),
    CaseState.TRANSPORT: frozenset({CaseState.ADMITTED, CaseState.CLOSED}),
    CaseState.ADMITTED: frozenset({CaseState.CLAIM_STARTED, CaseState.DISCHARGED}),
    CaseState.CLAIM_STARTED: frozenset({CaseState.DISCHARGED}),
    CaseState.DISCHARGED: frozenset({CaseState.FOLLOW_UP_DUE, CaseState.CLOSED}),
    CaseState.FOLLOW_UP_DUE: frozenset({CaseState.CLOSED}),
    CaseState.CLOSED: frozenset(),
}


class InvalidTransitionError(ValueError):
    """Raised when a requested case state transition is not permitted."""


def validate_transition(current_state: str, target_state: str) -> CaseState:
    """Validate a pathway transition and return target CaseState or raise clearly."""
    try:
        curr = CaseState(current_state)
    except ValueError as exc:
        raise InvalidTransitionError(f"Unknown current case state '{current_state}'") from exc

    try:
        nxt = CaseState(target_state)
    except ValueError as exc:
        raise InvalidTransitionError(f"Unknown target case state '{target_state}'") from exc

    allowed = ALLOWED_TRANSITIONS.get(curr, frozenset())
    if nxt not in allowed:
        allowed_names = sorted(s.value for s in allowed)
        raise InvalidTransitionError(
            f"Invalid transition from '{curr.value}' to '{nxt.value}'. Allowed: {allowed_names}"
        )
    return nxt


def encode_step_metadata(
    *,
    actor_id: str,
    actor_role: str,
    facility_id: str | None = None,
    facility_name: str | None = None,
    note: str = "",
) -> str:
    """Serialize pathway step metadata (who, facility, note) cleanly into PathwayStep.notes."""
    return json.dumps(
        {
            "actor_id": actor_id,
            "actor_role": actor_role,
            "facility_id": facility_id,
            "facility_name": facility_name,
            "note": note,
        },
        ensure_ascii=False,
    )


def decode_step_metadata(raw_notes: str | None) -> dict[str, Any]:
    """Decode PathwayStep.notes JSON metadata with safe plain-text fallback."""
    if not raw_notes:
        return {"actor_id": "system", "actor_role": "system", "facility_id": None, "facility_name": None, "note": ""}
    try:
        parsed = json.loads(raw_notes)
        if isinstance(parsed, dict):
            return parsed
    except json.JSONDecodeError:
        pass
    return {"actor_id": "system", "actor_role": "system", "facility_id": None, "facility_name": None, "note": raw_notes}


def advance_case_state(
    db: Session,
    *,
    case: Case,
    to_state: str,
    actor_id: str,
    actor_role: str,
    facility_id: str | None = None,
    facility_name: str | None = None,
    note: str = "",
    now: datetime | None = None,
    commit: bool = True,
) -> PathwayStep:
    """Advance a case along the pathway state machine, record PathwayStep, and audit log."""
    target = validate_transition(case.status, to_state)
    event_time = now or datetime.now(timezone.utc)
    if event_time.tzinfo is None:
        event_time = event_time.replace(tzinfo=timezone.utc)

    previous_state = case.status
    case.status = target.value
    if facility_id is not None:
        case.recommended_facility_id = facility_id

    step = PathwayStep(
        case_id=case.id,
        step_type=target.value,
        status="completed",
        notes=encode_step_metadata(
            actor_id=actor_id,
            actor_role=actor_role,
            facility_id=facility_id,
            facility_name=facility_name,
            note=note,
        ),
        completed_at=event_time,
    )
    db.add(step)
    db.flush()

    if target == CaseState.DISCHARGED:
        schedule_discharge_reminders(db, case_id=case.id, base_time=event_time)

    AuditRepository(db).log(
        actor=actor_id,
        actor_role=actor_role,
        action="pathway.step_recorded",
        payload={
            "case_id": case.id,
            "step_id": step.id,
            "from_state": previous_state,
            "to_state": target.value,
            "facility_id": facility_id,
            "note": note,
            "timestamp": event_time.isoformat(),
        },
    )
    if commit:
        db.commit()
        db.refresh(step)
    return step
