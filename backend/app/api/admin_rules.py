"""Admin & clinician rule lifecycle endpoints: edit drafts, submit, approve, retire, diff, CSV export."""

import csv
from datetime import datetime, timezone
import difflib
from io import StringIO
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session
import yaml

from app.core.audit import AuditRepository
from app.core.database import get_db
from app.core.security import Principal, Role, require_roles
from app.models.auth import User
from app.models.triage import Rule
from app.schemas.admin import (
    RuleTestRequest,
    RuleTestResponse,
    RuleUpsertRequest,
    RuleVersionResponse,
    RuleVersionsDiffResponse,
)
from app.triage.engine import evaluate_rules
from app.triage.keywords import apply_keyword_matches, match_keywords
from app.triage.loader import load_ontology, load_rules
from app.triage.review_packet import build_rule_review_packet_pdf
from app.triage.schemas import Features, RuleSpec

router = APIRouter(prefix="/admin/rules", tags=["admin-rules"])


def compute_rule_diff(old_yaml: str, new_yaml: str, *, from_ver: int, to_ver: int) -> str:
    """Compute a unified diff between two YAML rule versions."""
    lines = difflib.unified_diff(
        old_yaml.splitlines(keepends=True),
        new_yaml.splitlines(keepends=True),
        fromfile=f"v{from_ver}",
        tofile=f"v{to_ver}",
    )
    return "".join(lines)


def _validate_rule_yaml(yaml_body: str) -> RuleSpec:
    """Parse and validate a single YAML rule against RuleSpec and closed ontology."""
    try:
        parsed = yaml.safe_load(yaml_body)
    except yaml.YAMLError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid YAML syntax: {exc}",
        ) from exc

    if not isinstance(parsed, dict):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Rule YAML root must be a mapping",
        )

    try:
        spec = RuleSpec.model_validate(parsed)
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Rule schema validation failed: {exc}",
        ) from exc

    valid_ids = {item.id for item in load_ontology().items}
    unknown = [s for s in [*spec.when.all_symptoms, *spec.when.any_symptom] if s not in valid_ids]
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unknown ontology symptom IDs: {unknown}",
        )
    return spec


def sync_yaml_rules_if_empty(db: Session) -> None:
    """Seed DB rules table from YAML files once when empty."""
    has_any = db.execute(select(Rule.id).limit(1)).scalar_one_or_none()
    if has_any is not None:
        return
    for spec in load_rules():
        db.add(
            Rule(
                rule_code=spec.id,
                version=spec.version,
                status=spec.status,
                severity=spec.level.value,
                title=spec.message_en[:160],
                yaml_body=yaml.safe_dump(spec.model_dump(mode="json"), sort_keys=False, allow_unicode=True),
            )
        )
    db.commit()


def _to_rule_response(db: Session, row: Rule) -> RuleVersionResponse:
    reviewer_name: str | None = None
    if row.approved_by_user_id:
        reviewer = db.get(User, row.approved_by_user_id)
        if reviewer is not None:
            reviewer_name = reviewer.username
    return RuleVersionResponse(
        id=row.id,
        rule_code=row.rule_code,
        version=row.version,
        status=row.status,
        severity=row.severity,
        title=row.title,
        yaml_body=row.yaml_body,
        approved_by_user_id=row.approved_by_user_id,
        reviewer_username=reviewer_name,
        approved_at=row.approved_at,
        created_at=row.created_at,
    )


@router.get("", response_model=list[RuleVersionResponse])
def list_admin_rules(
    status_filter: str | None = Query(default=None, alias="status"),
    latest_only: bool = Query(default=True),
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> list[RuleVersionResponse]:
    """List triage rules with lifecycle status and version."""
    sync_yaml_rules_if_empty(db)
    stmt = select(Rule).order_by(Rule.rule_code.asc(), Rule.version.desc())
    rows = db.execute(stmt).scalars().all()

    if latest_only:
        seen: set[str] = set()
        filtered: list[Rule] = []
        for row in rows:
            if row.rule_code not in seen:
                seen.add(row.rule_code)
                filtered.append(row)
        rows = filtered

    if status_filter:
        rows = [r for r in rows if r.status == status_filter]

    return [_to_rule_response(db, r) for r in rows]


@router.put("", response_model=RuleVersionResponse, status_code=status.HTTP_201_CREATED)
@router.put("/{rule_code}", response_model=RuleVersionResponse, status_code=status.HTTP_201_CREATED)
def upsert_rule_draft_version(
    body: RuleUpsertRequest,
    rule_code: str | None = None,
    principal: Principal = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> RuleVersionResponse:
    """Create a new draft version row for a rule (admins edit drafts, never overwrite)."""
    spec = _validate_rule_yaml(body.yaml_body)
    target_code = rule_code or body.rule_code or spec.id
    if spec.id != target_code:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"YAML rule id '{spec.id}' must match target rule_code '{target_code}'",
        )

    existing_versions = db.execute(
        select(Rule).where(Rule.rule_code == target_code).order_by(Rule.version.desc())
    ).scalars().all()
    next_version = (existing_versions[0].version + 1) if existing_versions else 1

    normalized_spec = spec.model_copy(
        update={"version": next_version, "status": "draft", "reviewed_by": None}
    )
    canonical_yaml = yaml.safe_dump(
        normalized_spec.model_dump(mode="json"), sort_keys=False, allow_unicode=True
    )

    new_row = Rule(
        rule_code=target_code,
        version=next_version,
        status="draft",
        severity=normalized_spec.level.value,
        title=normalized_spec.message_en[:160],
        yaml_body=canonical_yaml,
        approved_by_user_id=None,
        approved_at=None,
    )
    db.add(new_row)
    db.flush()

    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.rule_edited",
        payload={
            "rule_id": new_row.id,
            "rule_code": target_code,
            "version": next_version,
            "status": "draft",
        },
    )
    db.commit()
    db.refresh(new_row)
    return _to_rule_response(db, new_row)


@router.post("/{rule_id}/submit", response_model=RuleVersionResponse)
def submit_rule_for_review(
    rule_id: str,
    principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> RuleVersionResponse:
    """Move a rule from draft to in_review."""
    row = db.get(Rule, rule_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")
    if row.status != "draft":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only draft rules can be submitted (current status: {row.status})",
        )

    row.status = "in_review"
    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.rule_submitted",
        payload={"rule_id": row.id, "rule_code": row.rule_code, "version": row.version},
    )
    db.commit()
    db.refresh(row)
    return _to_rule_response(db, row)


@router.post("/{rule_id}/approve", response_model=RuleVersionResponse)
def approve_rule(
    rule_id: str,
    principal: Principal = Depends(require_roles(Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> RuleVersionResponse:
    """Verified clinician-only approval transitioning in_review -> approved."""
    reviewer = db.get(User, principal.subject_id)
    if reviewer is None or not reviewer.verified_by_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an admin-verified clinician can approve rules",
        )

    row = db.get(Rule, rule_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")
    if row.status != "in_review":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Only in_review rules can be approved (current status: {row.status})",
        )

    parsed_yaml = yaml.safe_load(row.yaml_body) or {}
    rule_source = str(parsed_yaml.get("source") or "").strip()
    if "TO VERIFY" in rule_source.upper():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Rule source is TO VERIFY; enter an official source before approving.",
        )

    # Retire any previously approved version of the same rule_code
    prior_approved = db.execute(
        select(Rule).where(
            Rule.rule_code == row.rule_code,
            Rule.status == "approved",
            Rule.id != row.id,
        )
    ).scalars().all()
    for prior in prior_approved:
        prior.status = "retired"

    now = datetime.now(timezone.utc)
    row.status = "approved"
    row.approved_by_user_id = principal.subject_id
    row.approved_at = now

    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.rule_approved",
        payload={
            "rule_id": row.id,
            "rule_code": row.rule_code,
            "version": row.version,
            "reviewer_id": principal.subject_id,
            "approved_at": now.isoformat(),
        },
    )
    db.commit()
    db.refresh(row)
    return _to_rule_response(db, row)


@router.post("/{rule_id}/retire", response_model=RuleVersionResponse)
def retire_rule(
    rule_id: str,
    principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> RuleVersionResponse:
    """Retire a rule version."""
    row = db.get(Rule, rule_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")
    if row.status == "retired":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Rule already retired")

    row.status = "retired"
    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.rule_retired",
        payload={"rule_id": row.id, "rule_code": row.rule_code, "version": row.version},
    )
    db.commit()
    db.refresh(row)
    return _to_rule_response(db, row)


@router.get("/export.csv")
def export_approved_rules_csv(
    status_filter: str = Query(default="approved", alias="status"),
    principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> Response:
    """Export approved (or all when status=all) rules with reviewer names and reg numbers as CSV."""
    stmt = select(Rule).order_by(Rule.rule_code.asc(), Rule.version.desc())
    if status_filter.strip().lower() != "all":
        stmt = stmt.where(Rule.status == status_filter.strip().lower())
    rows = db.execute(stmt).scalars().all()

    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(
        [
            "rule_code",
            "version",
            "category",
            "severity",
            "title",
            "source",
            "reviewer",
            "reviewer_name",
            "registration_number",
            "approved_at",
            "status",
        ]
    )
    for row in rows:
        parsed = yaml.safe_load(row.yaml_body) or {}
        reviewer_username = ""
        reviewer_name = ""
        reg_no = ""
        if row.approved_by_user_id:
            u = db.get(User, row.approved_by_user_id)
            if u:
                reviewer_username = u.username
                reviewer_name = u.display_label or u.username
                reg_no = u.registration_number or ""
            else:
                reviewer_username = row.approved_by_user_id
                reviewer_name = row.approved_by_user_id
        writer.writerow(
            [
                row.rule_code,
                row.version,
                parsed.get("category", ""),
                row.severity,
                row.title,
                parsed.get("source", ""),
                reviewer_username,
                reviewer_name,
                reg_no,
                row.approved_at.isoformat() if row.approved_at else "",
                row.status,
            ]
        )

    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.rules_exported",
        payload={"exported_count": len(rows), "status_filter": status_filter},
        commit=True,
    )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="rules_export.csv"'},
    )


@router.get("/review-packet.pdf")
def download_rule_review_packet(
    category: str = Query(default="all"),
    principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> Response:
    """Generate a printable clinician sign-off PDF packet for a complaint area or all rules."""
    rows = db.execute(
        select(Rule).where(Rule.status != "retired").order_by(Rule.rule_code.asc(), Rule.version.desc())
    ).scalars().all()
    latest_by_code: dict[str, Rule] = {}
    for r in rows:
        if r.rule_code not in latest_by_code:
            latest_by_code[r.rule_code] = r
    pdf_bytes = build_rule_review_packet_pdf(list(latest_by_code.values()), category_filter=category)
    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.rule_packet_generated",
        payload={"category": category, "rule_count": len(latest_by_code)},
        commit=True,
    )
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="rule_review_{category}.pdf"'},
    )


class BulkReviewDecisionRequest(BaseModel):
    """Clinician bulk review decision payload."""

    decision: Literal["approve", "change", "reject"]
    comment: str = ""
    source: str | None = None
    yaml_body: str | None = None


@router.post("/{rule_id}/review-decision", response_model=RuleVersionResponse)
def bulk_review_rule_decision(
    rule_id: str,
    body: BulkReviewDecisionRequest,
    principal: Principal = Depends(require_roles(Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> RuleVersionResponse:
    """Verified clinician bulk review: approve, request change (new version), or reject with comment."""
    reviewer = db.get(User, principal.subject_id)
    if reviewer is None or not reviewer.verified_by_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only an admin-verified clinician can review/approve rules",
        )

    row = db.get(Rule, rule_id)
    if row is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")

    if body.decision in {"change", "reject"} and not body.comment.strip():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A comment is required when requesting a change or rejecting a rule.",
        )

    parsed_yaml = yaml.safe_load(body.yaml_body or row.yaml_body) or {}
    if body.source is not None and body.source.strip():
        parsed_yaml["source"] = body.source.strip()

    rule_source = str(parsed_yaml.get("source") or "").strip()
    if body.decision == "approve":
        if not rule_source or rule_source.upper() == "TO VERIFY":
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Rule source is TO VERIFY; enter an official source before approving.",
            )
        prior_approved = db.execute(
            select(Rule).where(
                Rule.rule_code == row.rule_code,
                Rule.status == "approved",
                Rule.id != row.id,
            )
        ).scalars().all()
        for prior in prior_approved:
            prior.status = "retired"
        row.yaml_body = yaml.safe_dump(parsed_yaml, sort_keys=False, allow_unicode=True)
        row.status = "approved"
        row.approved_by_user_id = principal.subject_id
        row.approved_at = datetime.now(timezone.utc)
        AuditRepository(db).log(
            actor=principal.subject_id,
            actor_role=principal.role.value,
            action="admin.rule_approved",
            payload={"rule_id": row.id, "rule_code": row.rule_code, "version": row.version, "comment": body.comment.strip()},
        )
        db.commit()
        db.refresh(row)
        return _to_rule_response(db, row)

    if body.decision == "change":
        max_ver = db.execute(
            select(func.max(Rule.version)).where(Rule.rule_code == row.rule_code)
        ).scalar_one()
        next_ver = int(max_ver or row.version) + 1
        parsed_yaml["version"] = next_ver
        parsed_yaml["status"] = "in_review"
        spec = _validate_rule_yaml(yaml.safe_dump(parsed_yaml, sort_keys=False, allow_unicode=True))
        row.status = "retired"
        new_row = Rule(
            rule_code=row.rule_code,
            version=next_ver,
            status="in_review",
            severity=spec.level.value,
            title=spec.message_en[:200],
            yaml_body=yaml.safe_dump(parsed_yaml, sort_keys=False, allow_unicode=True),
        )
        db.add(new_row)
        db.flush()
        AuditRepository(db).log(
            actor=principal.subject_id,
            actor_role=principal.role.value,
            action="admin.rule_change_requested",
            payload={"rule_code": row.rule_code, "from_version": row.version, "to_version": next_ver, "comment": body.comment.strip()},
        )
        db.commit()
        db.refresh(new_row)
        return _to_rule_response(db, new_row)

    # reject -> retire
    row.status = "retired"
    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.rule_rejected",
        payload={"rule_id": row.id, "rule_code": row.rule_code, "version": row.version, "comment": body.comment.strip()},
    )
    db.commit()
    db.refresh(row)
    return _to_rule_response(db, row)


@router.get("/{rule_id_or_code}/versions", response_model=RuleVersionsDiffResponse)
def get_rule_versions_and_diff(
    rule_id_or_code: str,
    from_version: int | None = Query(default=None),
    to_version: int | None = Query(default=None),
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> RuleVersionsDiffResponse:
    """Return full version history for a rule plus a unified diff between two versions."""
    by_id = db.get(Rule, rule_id_or_code)
    target_code = by_id.rule_code if by_id is not None else rule_id_or_code

    versions = db.execute(
        select(Rule).where(Rule.rule_code == target_code).order_by(Rule.version.desc())
    ).scalars().all()
    if not versions:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Rule not found")

    by_ver = {v.version: v for v in versions}
    diff_text = ""
    v_from = from_version
    v_to = to_version

    if len(versions) >= 2:
        if v_to is None:
            v_to = versions[0].version
        if v_from is None:
            v_from = versions[1].version
        if v_from in by_ver and v_to in by_ver:
            diff_text = compute_rule_diff(
                by_ver[v_from].yaml_body,
                by_ver[v_to].yaml_body,
                from_ver=v_from,
                to_ver=v_to,
            )

    return RuleVersionsDiffResponse(
        rule_code=target_code,
        versions=[_to_rule_response(db, v) for v in versions],
        diff_from_version=v_from,
        diff_to_version=v_to,
        unified_diff=diff_text,
    )


@router.post("/test", response_model=RuleTestResponse)
def test_candidate_rule(
    body: RuleTestRequest,
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
) -> RuleTestResponse:
    """Dry-run sample text through a candidate YAML rule without persisting."""
    try:
        spec = _validate_rule_yaml(body.yaml_body)
    except HTTPException as exc:
        return RuleTestResponse(valid=False, error=str(exc.detail))

    kw = match_keywords(body.text)
    symptoms = apply_keyword_matches({}, kw)
    features = Features(
        age_years=body.age_years,
        sex=body.sex,
        pregnant=body.pregnant,
        symptoms=symptoms,
        extraction_complete=True,
    )
    level, hits, _ = evaluate_rules(features, rules=[spec], allow_drafts=True)
    return RuleTestResponse(
        valid=True,
        rule_id=spec.id,
        fired=len(hits) > 0,
        level=level,
        matched_symptoms=kw.present_symptoms,
    )
