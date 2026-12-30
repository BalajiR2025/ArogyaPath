"""Clinician dashboard endpoints: anonymised case review, blind vignette labelling, CSV export."""

import csv
from datetime import datetime, timezone
from io import StringIO
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.database import get_db
from app.core.security import Principal, Role, require_roles
from app.models.triage import ClinicianFeedback, RuleHit, TriageSession, VignetteLabel
from app.schemas.clinician import (
    BlindVignetteItem,
    CaseFeedbackRequest,
    ClinicianCaseItem,
    ClinicianFeedbackResponse,
    RuleHitSummary,
    VignetteLabelRequest,
    VignetteLabelResponse,
    VignetteQueueResponse,
)

router = APIRouter(prefix="/clinician", tags=["clinician"])

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_VIGNETTES_CSV = REPO_ROOT / "evaluation" / "data" / "vignettes.csv"
VIGNETTE_EXPORT_COLUMNS = (
    "id",
    "language",
    "text",
    "age_group",
    "sex",
    "pregnant",
    "gold_level",
    "labeller_1",
    "labeller_2",
    "split",
    "category",
    "hard_case_type",
)


def _load_test_vignette_rows(csv_path: Path = DEFAULT_VIGNETTES_CSV) -> list[dict[str, str]]:
    if not csv_path.exists():
        return []
    rows: list[dict[str, str]] = []
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        for raw in csv.DictReader(fh):
            if (raw.get("split") or "").strip().lower() == "test":
                rows.append({k.strip(): (v or "").strip() for k, v in raw.items() if k})
    return rows


def _parse_bool_optional(raw: str) -> bool | None:
    low = raw.strip().lower()
    if low in {"true", "1", "yes"}:
        return True
    if low in {"false", "0", "no"}:
        return False
    return None


@router.get("/cases", response_model=list[ClinicianCaseItem])
def list_anonymised_cases(
    limit: int = Query(default=50, ge=1, le=200),
    principal: Principal = Depends(require_roles(Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> list[ClinicianCaseItem]:
    """Browse anonymised triage sessions for clinician quality review."""
    sessions = db.execute(
        select(TriageSession).order_by(TriageSession.created_at.desc()).limit(limit)
    ).scalars().all()
    if not sessions:
        return []

    sess_ids = [s.id for s in sessions]
    hits = db.execute(
        select(RuleHit).where(RuleHit.triage_session_id.in_(sess_ids))
    ).scalars().all()
    hits_by_sess: dict[str, list[RuleHitSummary]] = {}
    for h in hits:
        hits_by_sess.setdefault(h.triage_session_id, []).append(
            RuleHitSummary(
                rule_code=h.rule_code,
                rule_version=h.rule_version,
                severity=h.severity,
            )
        )

    feedback_rows = db.execute(
        select(ClinicianFeedback).where(
            ClinicianFeedback.triage_session_id.in_(sess_ids),
            ClinicianFeedback.clinician_user_id == principal.subject_id,
        )
    ).scalars().all()
    fb_by_sess = {fb.triage_session_id: fb for fb in feedback_rows}

    items: list[ClinicianCaseItem] = []
    for sess in sessions:
        fb = fb_by_sess.get(sess.id)
        items.append(
            ClinicianCaseItem(
                session_id=sess.id,
                session_ref=f"ANON-{sess.id[:8].upper()}",
                language=sess.language,
                raw_input=sess.raw_input,
                extracted_symptoms=dict(sess.extracted_symptoms_json or {}),
                rules_fired=hits_by_sess.get(sess.id, []),
                final_level=sess.final_level,
                created_at=sess.created_at,
                my_feedback=(
                    ClinicianFeedbackResponse(
                        id=fb.id,
                        triage_session_id=fb.triage_session_id,
                        judgment=fb.judgment,  # type: ignore[arg-type]
                        comment=fb.comment,
                        updated_at=fb.updated_at,
                    )
                    if fb is not None
                    else None
                ),
            )
        )
    return items


@router.post("/cases/{session_id}/feedback", response_model=ClinicianFeedbackResponse)
def submit_case_feedback(
    session_id: str,
    body: CaseFeedbackRequest,
    principal: Principal = Depends(require_roles(Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> ClinicianFeedbackResponse:
    """Store clinician judgment (agree, should_be_higher, should_be_lower) on a session."""
    sess = db.get(TriageSession, session_id)
    if sess is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Triage session not found")

    existing = db.execute(
        select(ClinicianFeedback).where(
            ClinicianFeedback.triage_session_id == session_id,
            ClinicianFeedback.clinician_user_id == principal.subject_id,
        )
    ).scalar_one_or_none()

    now = datetime.now(timezone.utc)
    if existing is None:
        existing = ClinicianFeedback(
            triage_session_id=session_id,
            clinician_user_id=principal.subject_id,
            judgment=body.judgment,
            comment=(body.comment or "").strip() or None,
            created_at=now,
            updated_at=now,
        )
        db.add(existing)
    else:
        existing.judgment = body.judgment
        existing.comment = (body.comment or "").strip() or None
        existing.updated_at = now

    db.flush()
    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="clinician.case_feedback",
        payload={
            "triage_session_id": session_id,
            "judgment": existing.judgment,
            "has_comment": bool(existing.comment),
        },
    )
    db.commit()
    db.refresh(existing)
    return ClinicianFeedbackResponse(
        id=existing.id,
        triage_session_id=existing.triage_session_id,
        judgment=existing.judgment,  # type: ignore[arg-type]
        comment=existing.comment,
        updated_at=existing.updated_at,
    )


@router.get("/vignettes", response_model=VignetteQueueResponse)
def list_blind_vignettes(
    principal: Principal = Depends(require_roles(Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> VignetteQueueResponse:
    """Return test vignettes strictly WITHOUT system output, gold label, or category hints."""
    rows = _load_test_vignette_rows()
    labels = db.execute(
        select(VignetteLabel).where(VignetteLabel.clinician_user_id == principal.subject_id)
    ).scalars().all()
    by_vid = {lbl.vignette_id: lbl for lbl in labels}

    items: list[BlindVignetteItem] = []
    labelled_count = 0
    for row in rows:
        vid = row["id"]
        lbl = by_vid.get(vid)
        if lbl is not None:
            labelled_count += 1
        items.append(
            BlindVignetteItem(
                id=vid,
                language=row["language"],
                text=row["text"],
                age_group=row["age_group"],
                sex=row["sex"],
                pregnant=_parse_bool_optional(row.get("pregnant", "")),
                my_label=lbl.chosen_level if lbl is not None else None,  # type: ignore[arg-type]
                my_comment=lbl.comment if lbl is not None else None,
            )
        )
    return VignetteQueueResponse(
        total_count=len(items),
        labelled_count=labelled_count,
        items=items,
    )


@router.post("/vignettes/{vignette_id}/label", response_model=VignetteLabelResponse)
def label_blind_vignette(
    vignette_id: str,
    body: VignetteLabelRequest,
    principal: Principal = Depends(require_roles(Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> VignetteLabelResponse:
    """Save a doctor's blind RED/AMBER/GREEN label for a test vignette."""
    rows = _load_test_vignette_rows()
    valid_ids = {r["id"] for r in rows}
    if vignette_id not in valid_ids:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Test vignette not found")

    existing = db.execute(
        select(VignetteLabel).where(
            VignetteLabel.vignette_id == vignette_id,
            VignetteLabel.clinician_user_id == principal.subject_id,
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if existing is None:
        existing = VignetteLabel(
            vignette_id=vignette_id,
            clinician_user_id=principal.subject_id,
            chosen_level=body.chosen_level,
            comment=(body.comment or "").strip() or None,
            created_at=now,
            updated_at=now,
        )
        db.add(existing)
    else:
        existing.chosen_level = body.chosen_level
        existing.comment = (body.comment or "").strip() or None
        existing.updated_at = now

    db.flush()
    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="clinician.vignette_labelled",
        payload={"vignette_id": vignette_id, "chosen_level": body.chosen_level},
    )
    db.commit()
    db.refresh(existing)

    labelled_count = len(
        db.execute(
            select(VignetteLabel.vignette_id).where(
                VignetteLabel.clinician_user_id == principal.subject_id,
                VignetteLabel.vignette_id.in_(valid_ids),
            )
        ).scalars().all()
    )
    return VignetteLabelResponse(
        vignette_id=vignette_id,
        chosen_level=existing.chosen_level,  # type: ignore[arg-type]
        comment=existing.comment,
        labelled_count=labelled_count,
        total_count=len(rows),
        updated_at=existing.updated_at,
    )


@router.get("/vignettes/export.csv")
def export_labelled_vignettes_csv(
    principal: Principal = Depends(require_roles(Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> Response:
    """Export labelled test vignettes in exact evaluation/data/vignettes.csv schema."""
    rows = _load_test_vignette_rows()
    all_labels = db.execute(
        select(VignetteLabel).order_by(VignetteLabel.updated_at.asc())
    ).scalars().all()
    labels_by_vid: dict[str, list[VignetteLabel]] = {}
    for lbl in all_labels:
        labels_by_vid.setdefault(lbl.vignette_id, []).append(lbl)

    buf = StringIO()
    writer = csv.writer(buf)
    writer.writerow(VIGNETTE_EXPORT_COLUMNS)
    exported = 0
    for row in rows:
        vid = row["id"]
        vid_labels = labels_by_vid.get(vid)
        if not vid_labels:
            continue
        # Prefer the requesting clinician's label for labeller_1/gold_level when present.
        mine = next((l for l in vid_labels if l.clinician_user_id == principal.subject_id), vid_labels[0])
        other = next((l for l in vid_labels if l.clinician_user_id != mine.clinician_user_id), mine)
        writer.writerow(
            [
                row["id"],
                row["language"],
                row["text"],
                row["age_group"],
                row["sex"],
                row.get("pregnant", ""),
                mine.chosen_level,
                mine.chosen_level,
                other.chosen_level,
                row.get("split", "test"),
                row.get("category", "other"),
                row.get("hard_case_type", "none"),
            ]
        )
        exported += 1

    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="clinician.vignettes_exported",
        payload={"exported_count": exported},
        commit=True,
    )
    return Response(
        content=buf.getvalue(),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="vignettes_labelled.csv"'},
    )
