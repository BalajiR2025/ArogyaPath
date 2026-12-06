"""Admin-protected endpoints for role verification and filtered audit inspection."""

from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.database import get_db
from app.core.security import Principal, Role, require_roles
from app.models.auth import AuditLog
from app.schemas.audit import AuditEntryResponse, AuditVerificationResponse

router = APIRouter(prefix="/admin", tags=["admin"])


def _parse_iso_dt(raw: str) -> datetime:
    dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


@router.get("/status")
def admin_status(
    principal: Principal = Depends(require_roles(Role.ADMIN)),
) -> dict[str, str]:
    """Return admin portal status for authenticated admin callers."""
    return {
        "status": "ok",
        "actor_id": principal.subject_id,
        "role": principal.role.value,
    }


@router.get("/audit-log", response_model=list[AuditEntryResponse])
def list_audit_log(
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _principal: Principal = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> list[AuditEntryResponse]:
    """List append-only audit log entries for admin review."""
    entries = AuditRepository(db).list_entries(limit=limit, offset=offset)
    return [AuditEntryResponse.model_validate(entry) for entry in entries]


@router.get("/audit", response_model=list[AuditEntryResponse])
def query_filtered_audit(
    case_id: str | None = Query(default=None),
    rule_id: str | None = Query(default=None),
    actor: str | None = Query(default=None),
    action: str | None = Query(default=None),
    date_from: str | None = Query(default=None),
    date_to: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> list[AuditEntryResponse]:
    """Filter append-only audit log entries by case, rule, actor, action, and date range."""
    stmt = select(AuditLog).order_by(AuditLog.id.desc())
    if actor:
        stmt = stmt.where(AuditLog.actor_id == actor)
    if action:
        stmt = stmt.where(AuditLog.action.contains(action))
    if case_id:
        stmt = stmt.where(AuditLog.payload_json.contains(case_id))
    if rule_id:
        stmt = stmt.where(AuditLog.payload_json.contains(rule_id))
    if date_from:
        stmt = stmt.where(AuditLog.created_at >= _parse_iso_dt(date_from))
    if date_to:
        stmt = stmt.where(AuditLog.created_at <= _parse_iso_dt(date_to))

    rows = db.execute(stmt.offset(offset).limit(limit)).scalars().all()
    return [AuditEntryResponse.model_validate(entry) for entry in rows]


@router.get("/audit/verify", response_model=AuditVerificationResponse)
def verify_audit_chain_portal(
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> AuditVerificationResponse:
    """Verify the cryptographic hash chain for the admin/clinician portal."""
    result = AuditRepository(db).verify_chain()
    return AuditVerificationResponse(
        valid=result.valid,
        checked_count=result.checked_count,
        broken_at_id=result.broken_at_id,
        reason=result.reason,
    )


@router.get("/audit-log/verify", response_model=AuditVerificationResponse)
def verify_audit_log(
    _principal: Principal = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> AuditVerificationResponse:
    """Verify the cryptographic hash chain across the entire audit_log table (admin only)."""
    result = AuditRepository(db).verify_chain()
    return AuditVerificationResponse(
        valid=result.valid,
        checked_count=result.checked_count,
        broken_at_id=result.broken_at_id,
        reason=result.reason,
    )
