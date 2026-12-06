"""Consent verification helpers and FastAPI triage guard dependency."""

from typing import Callable

from fastapi import Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import Principal, get_current_principal
from app.models.auth import Consent

DEFAULT_TRIAGE_CONSENT_PURPOSE = "triage_navigation"


def has_valid_consent(
    db: Session,
    *,
    subject_id: str,
    purpose: str = DEFAULT_TRIAGE_CONSENT_PURPOSE,
) -> bool:
    """Return True if the subject's latest consent record for purpose is granted."""
    latest = db.execute(
        select(Consent)
        .where(Consent.subject_id == subject_id, Consent.purpose == purpose)
        .order_by(Consent.created_at.desc(), Consent.id.desc())
        .limit(1)
    ).scalar_one_or_none()
    return bool(latest is not None and latest.granted)


def require_consent(
    purpose: str = DEFAULT_TRIAGE_CONSENT_PURPOSE,
) -> Callable[..., Principal]:
    """FastAPI dependency that refuses requests lacking recorded consent."""

    def _consent_guard(
        principal: Principal = Depends(get_current_principal),
        db: Session = Depends(get_db),
    ) -> Principal:
        if not has_valid_consent(db, subject_id=principal.subject_id, purpose=purpose):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Recorded consent required for purpose '{purpose}'",
            )
        return principal

    return _consent_guard
