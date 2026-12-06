"""Privacy retention job removing expired raw text and location while preserving metrics."""

from datetime import datetime, timedelta, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.models.triage import TriageSession

REDACTED_SENTINEL = "[REDACTED_AFTER_RETENTION]"


def purge_expired_triage_pii(
    db: Session,
    *,
    retention_days: int,
    now: datetime | None = None,
) -> int:
    """Clear raw_input, normalized_input, and location keys after retention_days.

    Preserves final_level, keyword_level, rules_level, llm_level, rule_hits, and timestamp.
    """
    if retention_days < 0:
        raise ValueError("retention_days must be non-negative")

    ref_now = now or datetime.now(timezone.utc)
    if ref_now.tzinfo is None:
        ref_now = ref_now.replace(tzinfo=timezone.utc)
    cutoff = ref_now - timedelta(days=retention_days)

    stmt = select(TriageSession).where(
        TriageSession.created_at <= cutoff,
        TriageSession.raw_input != REDACTED_SENTINEL,
    )
    sessions = db.execute(stmt).scalars().all()
    if not sessions:
        return 0

    for session in sessions:
        session.raw_input = REDACTED_SENTINEL
        session.normalized_input = None
        if isinstance(session.extracted_symptoms_json, dict):
            cleaned_extract = {
                k: v
                for k, v in session.extracted_symptoms_json.items()
                if k not in {"location", "lat", "lon", "raw_text", "coordinates"}
            }
            session.extracted_symptoms_json = cleaned_extract

    AuditRepository(db).log(
        actor="retention_job",
        actor_role="system",
        action="privacy.retention_purged",
        payload={
            "purged_sessions": len(sessions),
            "retention_days": retention_days,
            "cutoff_iso": cutoff.isoformat(),
        },
        commit=True,
    )
    return len(sessions)
