"""ASHA worker household management and idempotent offline batch sync endpoints."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.database import get_db
from app.core.security import Principal, Role, require_roles
from app.models.household import Household, Member
from app.models.pathway import PathwayStep, Reminder
from app.models.triage import Case, TriageSession
from app.pathway.state_machine import encode_step_metadata
from app.schemas.pathway import (
    HouseholdCreateRequest,
    HouseholdResponse,
    MemberCreateRequest,
    MemberResponse,
    SyncBatchRequest,
    SyncBatchResponse,
    SyncItemResult,
)

router = APIRouter(tags=["asha"])


def _build_member_response(db: Session, member: Member) -> MemberResponse:
    latest_case = db.execute(
        select(Case)
        .where(Case.member_id == member.id)
        .order_by(Case.created_at.desc())
        .limit(1)
    ).scalar_one_or_none()
    return MemberResponse(
        id=member.id,
        household_id=member.household_id,
        pseudonym=member.pseudonym,
        age_years=member.age_years,
        sex=member.sex,
        pregnancy_status=member.pregnancy_status,
        chronic_flags=list(member.chronic_flags_json or [])
        if isinstance(member.chronic_flags_json, list)
        else [],
        latest_case_id=latest_case.id if latest_case else None,
        latest_triage_level=latest_case.current_triage_level if latest_case else None,
    )


def _build_household_response(db: Session, hh: Household) -> HouseholdResponse:
    members = db.execute(
        select(Member).where(Member.household_id == hh.id).order_by(Member.created_at.asc())
    ).scalars().all()
    return HouseholdResponse(
        id=hh.id,
        household_code=hh.household_code,
        asha_user_id=hh.asha_user_id,
        district=hh.district,
        block=hh.block,
        village_or_ward=hh.village_or_ward,
        income_band=hh.income_band,
        ration_card_type=hh.ration_card_type,
        members=[_build_member_response(db, m) for m in members],
    )


@router.post("/households", response_model=HouseholdResponse, status_code=status.HTTP_201_CREATED)
def create_household(
    body: HouseholdCreateRequest,
    principal: Principal = Depends(require_roles(Role.ASHA, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> HouseholdResponse:
    """Create a synthetic household assigned to the authenticated ASHA worker."""
    dup = db.execute(
        select(Household).where(Household.household_code == body.household_code)
    ).scalar_one_or_none()
    if dup is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Household code '{body.household_code}' already exists",
        )

    hh = Household(
        **(dict(id=body.id) if body.id else {}),
        household_code=body.household_code,
        asha_user_id=principal.subject_id,
        district=body.district,
        block=body.block,
        village_or_ward=body.village_or_ward,
        income_band=body.income_band,
        ration_card_type=body.ration_card_type,
    )
    db.add(hh)
    db.flush()
    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="asha.household_created",
        payload={"household_id": hh.id, "household_code": hh.household_code},
    )
    db.commit()
    db.refresh(hh)
    return _build_household_response(db, hh)


@router.post(
    "/households/{household_id}/members",
    response_model=MemberResponse,
    status_code=status.HTTP_201_CREATED,
)
def add_household_member(
    household_id: str,
    body: MemberCreateRequest,
    principal: Principal = Depends(require_roles(Role.ASHA, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> MemberResponse:
    """Add a synthetic member to a household owned by this ASHA worker."""
    hh = db.get(Household, household_id)
    if hh is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Household not found")
    if hh.asha_user_id != principal.subject_id and principal.role != Role.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="ASHA workers can only modify their own households",
        )

    member = Member(
        **(dict(id=body.id) if body.id else {}),
        household_id=hh.id,
        pseudonym=body.pseudonym,
        age_years=body.age_years,
        sex=body.sex,
        pregnancy_status=body.pregnancy_status,
        chronic_flags_json=body.chronic_flags,
    )
    db.add(member)
    db.flush()
    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="asha.member_added",
        payload={"household_id": hh.id, "member_id": member.id},
    )
    db.commit()
    db.refresh(member)
    return _build_member_response(db, member)


@router.get("/households", response_model=list[HouseholdResponse])
def list_own_households(
    principal: Principal = Depends(require_roles(Role.ASHA, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> list[HouseholdResponse]:
    """Return ONLY households owned by the authenticated ASHA worker."""
    rows = db.execute(
        select(Household)
        .where(Household.asha_user_id == principal.subject_id)
        .order_by(Household.created_at.desc())
    ).scalars().all()
    return [_build_household_response(db, hh) for hh in rows]


@router.get("/asha/dashboard")
def get_asha_dashboard(
    principal: Principal = Depends(require_roles(Role.ASHA, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, object]:
    """Return ASHA worker's own households, reminders due today, and case summary counts."""
    households = db.execute(
        select(Household)
        .where(Household.asha_user_id == principal.subject_id)
        .order_by(Household.created_at.desc())
    ).scalars().all()
    hh_responses = [_build_household_response(db, hh) for hh in households]

    hh_ids = [hh.id for hh in households]
    member_ids: list[str] = []
    if hh_ids:
        member_ids = list(
            db.execute(select(Member.id).where(Member.household_id.in_(hh_ids))).scalars().all()
        )

    cases_stmt = select(Case).where(Case.created_by_user_id == principal.subject_id)
    own_cases = list(db.execute(cases_stmt).scalars().all())
    if member_ids:
        member_cases = db.execute(select(Case).where(Case.member_id.in_(member_ids))).scalars().all()
        seen_case_ids = {c.id for c in own_cases}
        for mc in member_cases:
            if mc.id not in seen_case_ids:
                own_cases.append(mc)
                seen_case_ids.add(mc.id)

    summary = {
        "total_cases": len(own_cases),
        "red_cases": sum(1 for c in own_cases if (c.current_triage_level or "").upper() == "RED"),
        "amber_cases": sum(1 for c in own_cases if (c.current_triage_level or "").upper() == "AMBER"),
        "green_cases": sum(1 for c in own_cases if (c.current_triage_level or "").upper() == "GREEN"),
        "open_cases": sum(1 for c in own_cases if c.status != "closed"),
    }

    reminders_due_today: list[dict[str, object]] = []
    if own_cases:
        now = datetime.now(timezone.utc)
        end_of_today = now.replace(hour=23, minute=59, second=59, microsecond=999999)
        case_ids = [c.id for c in own_cases]
        due_rows = db.execute(
            select(Reminder)
            .where(
                Reminder.case_id.in_(case_ids),
                Reminder.due_at <= end_of_today,
                Reminder.status != "cancelled",
            )
            .order_by(Reminder.due_at.asc())
        ).scalars().all()
        for rem in due_rows:
            reminders_due_today.append(
                {
                    "id": rem.id,
                    "case_id": rem.case_id,
                    "due_at": rem.due_at.isoformat(),
                    "channel": rem.channel,
                    "message": rem.message,
                    "status": rem.status,
                }
            )

    return {
        "households": [h.model_dump() for h in hh_responses],
        "reminders_due_today": reminders_due_today,
        "case_summary": summary,
    }


@router.post("/sync/batch", response_model=SyncBatchResponse)
def sync_offline_batch(
    body: SyncBatchRequest,
    principal: Principal = Depends(require_roles(Role.ASHA, Role.ADMIN)),
    db: Session = Depends(get_db),
) -> SyncBatchResponse:
    """Idempotently ingest offline-created households, members, and triage cases."""
    results: list[SyncItemResult] = []
    audit = AuditRepository(db)

    # 1. Households
    for item in body.households:
        existing_id = db.get(Household, item.client_id)
        if existing_id is not None:
            if existing_id.asha_user_id == principal.subject_id:
                results.append(
                    SyncItemResult(
                        client_id=item.client_id,
                        entity_type="household",
                        status="already_synced",
                    )
                )
            else:
                results.append(
                    SyncItemResult(
                        client_id=item.client_id,
                        entity_type="household",
                        status="conflict",
                        reason="Client UUID already belongs to another ASHA worker",
                    )
                )
            continue

        code_collision = db.execute(
            select(Household).where(Household.household_code == item.household_code)
        ).scalar_one_or_none()
        if code_collision is not None:
            results.append(
                SyncItemResult(
                    client_id=item.client_id,
                    entity_type="household",
                    status="conflict",
                    reason=f"household_code '{item.household_code}' already exists under another ID",
                )
            )
            continue

        db.add(
            Household(
                id=item.client_id,
                household_code=item.household_code,
                asha_user_id=principal.subject_id,
                district=item.district,
                block=item.block,
                village_or_ward=item.village_or_ward,
                income_band=item.income_band,
                ration_card_type=item.ration_card_type,
            )
        )
        db.flush()
        audit.log(
            actor=principal.subject_id,
            actor_role=principal.role.value,
            action="sync.household_created",
            payload={"household_id": item.client_id, "household_code": item.household_code},
        )
        results.append(
            SyncItemResult(client_id=item.client_id, entity_type="household", status="created")
        )

    # 2. Members
    for m_item in body.members:
        existing_m = db.get(Member, m_item.client_id)
        parent_hh = db.get(Household, m_item.household_id)
        if existing_m is not None:
            hh_of_existing = db.get(Household, existing_m.household_id)
            if hh_of_existing and hh_of_existing.asha_user_id == principal.subject_id:
                results.append(
                    SyncItemResult(
                        client_id=m_item.client_id,
                        entity_type="member",
                        status="already_synced",
                    )
                )
            else:
                results.append(
                    SyncItemResult(
                        client_id=m_item.client_id,
                        entity_type="member",
                        status="conflict",
                        reason="Member UUID belongs to another ASHA worker",
                    )
                )
            continue

        if parent_hh is None or parent_hh.asha_user_id != principal.subject_id:
            results.append(
                SyncItemResult(
                    client_id=m_item.client_id,
                    entity_type="member",
                    status="conflict",
                    reason="Referenced household missing or owned by another ASHA worker",
                )
            )
            continue

        db.add(
            Member(
                id=m_item.client_id,
                household_id=m_item.household_id,
                pseudonym=m_item.pseudonym,
                age_years=m_item.age_years,
                sex=m_item.sex,
                pregnancy_status=m_item.pregnancy_status,
                chronic_flags_json=m_item.chronic_flags,
            )
        )
        db.flush()
        audit.log(
            actor=principal.subject_id,
            actor_role=principal.role.value,
            action="sync.member_created",
            payload={"member_id": m_item.client_id, "household_id": m_item.household_id},
        )
        results.append(
            SyncItemResult(client_id=m_item.client_id, entity_type="member", status="created")
        )

    # 3. Offline Triage Cases
    for t_item in body.triage_cases:
        existing_c = db.get(Case, t_item.client_id)
        if existing_c is not None:
            if existing_c.created_by_user_id == principal.subject_id:
                results.append(
                    SyncItemResult(
                        client_id=t_item.client_id,
                        entity_type="triage_case",
                        status="already_synced",
                    )
                )
            else:
                results.append(
                    SyncItemResult(
                        client_id=t_item.client_id,
                        entity_type="triage_case",
                        status="conflict",
                        reason="Case UUID belongs to another user",
                    )
                )
            continue

        if t_item.member_id is not None:
            mem = db.get(Member, t_item.member_id)
            hh = db.get(Household, mem.household_id) if mem else None
            if hh is None or hh.asha_user_id != principal.subject_id:
                results.append(
                    SyncItemResult(
                        client_id=t_item.client_id,
                        entity_type="triage_case",
                        status="conflict",
                        reason="Referenced member missing or owned by another ASHA worker",
                    )
                )
                continue

        event_time = t_item.created_at or datetime.now(timezone.utc)
        case = Case(
            id=t_item.client_id,
            subject_id=t_item.member_id or principal.subject_id,
            member_id=t_item.member_id,
            created_by_user_id=principal.subject_id,
            language=t_item.language,
            current_triage_level=t_item.final_level,
            status="triaged",
        )
        db.add(case)
        db.flush()

        ts = TriageSession(
            case_id=case.id,
            subject_id=case.subject_id,
            raw_input=t_item.raw_input,
            normalized_input=t_item.raw_input,
            language=t_item.language,
            extracted_symptoms_json={"_meta": {"llm_used": False, "offline_sync": True}},
            final_level=t_item.final_level,
            llm_status="offline_rules_keywords",
            extraction_complete=False,
            open_question_count=0,
            reasons_json=t_item.reasons,
        )
        db.add(ts)
        db.add(
            PathwayStep(
                case_id=case.id,
                step_type="triaged",
                status="completed",
                notes=encode_step_metadata(
                    actor_id=principal.subject_id,
                    actor_role=principal.role.value,
                    note="Offline triage (rules+keywords) synced",
                ),
                completed_at=event_time,
            )
        )
        db.flush()
        audit.log(
            actor=principal.subject_id,
            actor_role=principal.role.value,
            action="sync.triage_case_created",
            payload={
                "case_id": case.id,
                "level": t_item.final_level,
                "rule_ids": [h.get("rule_id") for h in t_item.rule_hits],
                "rule_versions": [h.get("version") for h in t_item.rule_hits],
                "inputs": {"language": t_item.language, "offline_sync": True},
                "timestamp": event_time.isoformat(),
            },
        )
        results.append(
            SyncItemResult(
                client_id=t_item.client_id, entity_type="triage_case", status="created"
            )
        )

    db.commit()
    return SyncBatchResponse(
        results=results,
        created_count=sum(1 for r in results if r.status == "created"),
        already_synced_count=sum(1 for r in results if r.status == "already_synced"),
        conflict_count=sum(1 for r in results if r.status == "conflict"),
    )
