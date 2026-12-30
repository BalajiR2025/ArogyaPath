"""Admin-only staff allowlist CRUD endpoints with clinician verification and audit logging."""

from datetime import datetime, timezone
import re

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.database import get_db
from app.core.security import Principal, Role, require_roles
from app.models.auth import RoleAllowlist, User
from app.schemas.auth import StaffCreateRequest, StaffMemberResponse, StaffUpdateRequest

router = APIRouter(prefix="/admin/staff", tags=["admin-staff"])

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _normalize_and_validate_email(raw: str) -> str:
    email = raw.strip().lower()
    if not EMAIL_RE.match(email):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="A valid staff email address is required",
        )
    return email


def _sync_linked_user(db: Session, entry: RoleAllowlist) -> User | None:
    user = db.execute(select(User).where(User.email == entry.email)).scalar_one_or_none()
    if user is None:
        return None
    user.role = entry.role
    if entry.full_name is not None:
        user.display_label = entry.full_name
    user.council = entry.council
    user.registration_number = entry.registration_number
    user.verified_by_admin = entry.is_verified if entry.role == Role.CLINICIAN.value else entry.is_verified
    user.is_active = entry.is_active
    return user


def _to_response(db: Session, entry: RoleAllowlist) -> StaffMemberResponse:
    linked = db.execute(select(User).where(User.email == entry.email)).scalar_one_or_none()
    return StaffMemberResponse(
        id=entry.id,
        email=entry.email,
        role=entry.role,  # type: ignore[arg-type]
        full_name=entry.full_name,
        council=entry.council,
        registration_number=entry.registration_number,
        is_verified=entry.is_verified,
        is_active=entry.is_active,
        added_by=entry.added_by,
        verified_by=entry.verified_by,
        verified_at=entry.verified_at,
        linked_user_id=linked.id if linked else None,
        created_at=entry.created_at,
        updated_at=entry.updated_at,
    )


@router.get("", response_model=list[StaffMemberResponse])
def list_staff(
    _principal: Principal = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> list[StaffMemberResponse]:
    """List all staff allowlist entries (admin only)."""
    rows = db.execute(select(RoleAllowlist).order_by(RoleAllowlist.email.asc())).scalars().all()
    return [_to_response(db, row) for row in rows]


@router.post("", response_model=StaffMemberResponse, status_code=status.HTTP_201_CREATED)
def add_staff(
    body: StaffCreateRequest,
    principal: Principal = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> StaffMemberResponse:
    """Add a staff member by email and role to the allowlist (admin only, audit-logged)."""
    email = _normalize_and_validate_email(body.email)
    existing = db.execute(select(RoleAllowlist).where(RoleAllowlist.email == email)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Staff email '{email}' is already on the allowlist",
        )

    now = datetime.now(timezone.utc)
    is_verified = bool(body.is_verified)
    entry = RoleAllowlist(
        email=email,
        role=body.role,
        full_name=(body.full_name or "").strip() or None,
        council=(body.council or "").strip() or None,
        registration_number=(body.registration_number or "").strip() or None,
        is_verified=is_verified,
        is_active=bool(body.is_active),
        added_by=principal.username or principal.subject_id,
        verified_by=(principal.username or principal.subject_id) if is_verified else None,
        verified_at=now if is_verified else None,
    )
    db.add(entry)
    db.flush()
    _sync_linked_user(db, entry)

    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.staff_added",
        payload={
            "staff_id": entry.id,
            "email": entry.email,
            "role": entry.role,
            "is_verified": entry.is_verified,
            "is_active": entry.is_active,
        },
    )
    db.commit()
    db.refresh(entry)
    return _to_response(db, entry)


@router.patch("/{staff_id}", response_model=StaffMemberResponse)
def update_staff(
    staff_id: str,
    body: StaffUpdateRequest,
    principal: Principal = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> StaffMemberResponse:
    """Edit role, clinician credentials, verification status, or active flag (admin only)."""
    entry = db.get(RoleAllowlist, staff_id)
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staff entry not found")

    if body.role is not None:
        entry.role = body.role
    if body.full_name is not None:
        entry.full_name = body.full_name.strip() or None
    if body.council is not None:
        entry.council = body.council.strip() or None
    if body.registration_number is not None:
        entry.registration_number = body.registration_number.strip() or None
    if body.is_active is not None:
        entry.is_active = body.is_active

    verified_changed = False
    if body.is_verified is not None and body.is_verified != entry.is_verified:
        entry.is_verified = body.is_verified
        verified_changed = True
        if body.is_verified:
            entry.verified_by = principal.username or principal.subject_id
            entry.verified_at = datetime.now(timezone.utc)
        else:
            entry.verified_by = None
            entry.verified_at = None

    _sync_linked_user(db, entry)

    action = (
        "admin.staff_verified"
        if verified_changed and entry.is_verified
        else "admin.staff_disabled"
        if body.is_active is False
        else "admin.staff_updated"
    )
    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action=action,
        payload={
            "staff_id": entry.id,
            "email": entry.email,
            "role": entry.role,
            "is_verified": entry.is_verified,
            "is_active": entry.is_active,
            "council": entry.council,
            "registration_number": entry.registration_number,
        },
    )
    db.commit()
    db.refresh(entry)
    return _to_response(db, entry)


@router.delete("/{staff_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_staff(
    staff_id: str,
    principal: Principal = Depends(require_roles(Role.ADMIN)),
    db: Session = Depends(get_db),
) -> Response:
    """Remove a staff entry from the allowlist and downgrade/disable any linked user."""
    entry = db.get(RoleAllowlist, staff_id)
    if entry is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Staff entry not found")

    if entry.role == Role.ADMIN.value and entry.is_active:
        active_admins = db.execute(
            select(RoleAllowlist).where(
                RoleAllowlist.role == Role.ADMIN.value,
                RoleAllowlist.is_active.is_(True),
            )
        ).scalars().all()
        if len(active_admins) <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot remove the last active administrator",
            )

    linked = db.execute(select(User).where(User.email == entry.email)).scalar_one_or_none()
    if linked is not None:
        linked.role = Role.PATIENT.value
        linked.verified_by_admin = False
        linked.is_active = False

    email = entry.email
    role = entry.role
    db.delete(entry)
    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.staff_removed",
        payload={"staff_id": staff_id, "email": email, "role": role},
    )
    db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
