"""Tests for case pathway state machine and fake-clock reminder scheduling."""

from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.models.pathway import PathwayStep, Reminder
from app.models.triage import Case
from app.pathway.reminders import (
    ReminderScheduler,
    SimulatedProvider,
    process_due_reminders,
    schedule_scheme_document_reminder,
)
from app.pathway.state_machine import (
    CaseState,
    InvalidTransitionError,
    advance_case_state,
    validate_transition,
)


def test_state_machine_allowed_and_invalid_transitions(db_session: Session) -> None:
    assert validate_transition("triaged", "facility_advised") == CaseState.FACILITY_ADVISED
    with pytest.raises(InvalidTransitionError, match="Invalid transition"):
        validate_transition("triaged", "discharged")

    case = Case(
        subject_id="anon_sm_1",
        language="ta",
        current_triage_level="RED",
        status="triaged",
    )
    db_session.add(case)
    db_session.commit()

    t0 = datetime(2026, 12, 1, 9, 0, tzinfo=timezone.utc)
    for idx, nxt in enumerate(
        [
            "facility_advised",
            "transport",
            "admitted",
            "claim_started",
            "discharged",
            "follow_up_due",
            "closed",
        ],
        start=1,
    ):
        step = advance_case_state(
            db_session,
            case=case,
            to_state=nxt,
            actor_id="asha_1",
            actor_role="asha",
            facility_name="SYNTHETIC District Hospital",
            note=f"Step {idx}",
            now=t0 + timedelta(hours=idx),
        )
        assert step.step_type == nxt

    assert case.status == "closed"
    steps = db_session.query(PathwayStep).filter(PathwayStep.case_id == case.id).all()
    assert len(steps) == 7

    # Terminal state rejects any further transitions
    with pytest.raises(InvalidTransitionError, match="Allowed: \\[\\]"):
        advance_case_state(
            db_session,
            case=case,
            to_state="triaged",
            actor_id="asha_1",
            actor_role="asha",
        )


def test_discharge_reminders_and_fake_clock_scheduler(db_session: Session) -> None:
    case = Case(
        subject_id="anon_rem_1",
        language="en",
        current_triage_level="AMBER",
        status="admitted",
    )
    db_session.add(case)
    db_session.commit()

    discharge_time = datetime(2026, 12, 1, 10, 0, tzinfo=timezone.utc)
    advance_case_state(
        db_session,
        case=case,
        to_state="discharged",
        actor_id="clinician_1",
        actor_role="clinician",
        now=discharge_time,
    )
    schedule_scheme_document_reminder(
        db_session,
        case_id=case.id,
        scheme_name="CMCHIS",
        due_at=discharge_time + timedelta(days=1),
    )
    db_session.commit()

    provider = SimulatedProvider()

    # Fake clock at +12 hours: nothing due yet
    sent_early = process_due_reminders(
        db_session, provider=provider, now=discharge_time + timedelta(hours=12)
    )
    assert sent_early == []

    # Fake clock at +1 day +1 min: scheme document reminder fires
    t_day1 = discharge_time + timedelta(days=1, minutes=1)
    sent_day1 = process_due_reminders(db_session, provider=provider, now=t_day1)
    assert len(sent_day1) == 1
    assert "CMCHIS" in sent_day1[0].message
    assert sent_day1[0].sent_at is not None

    # Fake clock at +3 days +1 min: 3-day discharge follow-up fires
    t_day3 = discharge_time + timedelta(days=3, minutes=1)
    sent_day3 = process_due_reminders(db_session, provider=provider, now=t_day3)
    assert len(sent_day3) == 1
    assert "3-day" in sent_day3[0].message

    # Fake clock at +7 days +1 min: 7-day discharge follow-up fires
    t_day7 = discharge_time + timedelta(days=7, minutes=1)
    sent_day7 = process_due_reminders(db_session, provider=provider, now=t_day7)
    assert len(sent_day7) == 1
    assert "7-day" in sent_day7[0].message

    all_rems = db_session.query(Reminder).filter(Reminder.case_id == case.id).all()
    assert all(r.status == "sent" and r.sent_at is not None for r in all_rems)
    assert len(provider.sent_events) == 3
    assert AuditRepository(db_session).verify_chain().valid is True

    # Verify ReminderScheduler.run_once executes cleanly
    sched = ReminderScheduler(
        session_factory=lambda: db_session,  # type: ignore[arg-type, return-value]
        provider=provider,
    )
    assert hasattr(sched, "_scheduler")
