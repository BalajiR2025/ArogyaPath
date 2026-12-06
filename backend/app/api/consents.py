"""Consent recording endpoint."""

from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.database import get_db
from app.core.security import Principal, get_current_principal
from app.models.auth import Consent
from app.schemas.consent import ConsentCreateRequest, ConsentResponse

router = APIRouter(prefix="/consents", tags=["consents"])


@router.post("", response_model=ConsentResponse, status_code=status.HTTP_201_CREATED)
def record_consent(
    body: ConsentCreateRequest,
    principal: Principal = Depends(get_current_principal),
    db: Session = Depends(get_db),
) -> Consent:
    """Record a subject's consent decision with purpose, text_version, and timestamp."""
    consent = Consent(
        subject_id=principal.subject_id,
        subject_type=principal.subject_type,
        purpose=body.purpose,
        text_version=body.text_version,
        granted=body.granted,
    )
    db.add(consent)
    db.flush()
    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="consent.recorded",
        payload={
            "consent_id": consent.id,
            "purpose": consent.purpose,
            "text_version": consent.text_version,
            "granted": consent.granted,
        },
    )
    db.commit()
    db.refresh(consent)
    return consent
