"""Facility admin endpoints and signed-token hospital self-reporting form."""

from datetime import datetime, timedelta, timezone
import hashlib
import hmac
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.core.database import get_db
from app.core.security import Principal, Role, _b64url_decode, _b64url_encode, require_roles
from app.facilities.importer import ALLOWED_CAPABILITIES
from app.models.facility import Facility, FacilityCapability
from app.schemas.admin import (
    AdminFacilityResponse,
    AdminFacilityUpdateRequest,
    HospitalSelfReportGetResponse,
    HospitalSelfReportUpdateRequest,
    HospitalTokenResponse,
)

router = APIRouter(tags=["admin-facilities"])


def compute_freshness_color(
    last_verified: datetime, *, now: datetime | None = None
) -> Literal["green", "amber", "red"]:
    """Classify facility verification freshness: green <= 30d, amber <= 90d, red > 90d."""
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    lv = (
        last_verified.replace(tzinfo=timezone.utc)
        if last_verified.tzinfo is None
        else last_verified.astimezone(timezone.utc)
    )
    age_days = (ref - lv).total_seconds() / 86400.0
    if age_days <= 30.0:
        return "green"
    if age_days <= 90.0:
        return "amber"
    return "red"


def create_hospital_update_token(*, facility_id: str, secret: str, expires_days: int = 30) -> str:
    """Create a signed token allowing a facility to self-update 24x7 and bed note."""
    if not secret:
        raise RuntimeError("JWT_SECRET must be configured")
    exp = int((datetime.now(timezone.utc) + timedelta(days=expires_days)).timestamp())
    payload = _b64url_encode(
        json.dumps(
            {"facility_id": facility_id, "scope": "facility_self_report", "exp": exp},
            separators=(",", ":"),
        ).encode("utf-8")
    )
    sig = _b64url_encode(
        hmac.new(secret.encode("utf-8"), payload.encode("ascii"), hashlib.sha256).digest()
    )
    return f"{payload}.{sig}"


def verify_hospital_update_token(token: str, *, secret: str) -> str:
    """Verify hospital self-update token and return facility_id."""
    if not token or not secret or "." not in token:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token")
    payload_b64, sig_b64 = token.split(".", 1)
    expected_sig = _b64url_encode(
        hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).digest()
    )
    if not hmac.compare_digest(sig_b64.encode("utf-8"), expected_sig.encode("utf-8")):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")
    try:
        data = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except Exception as exc:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Malformed token") from exc
    if data.get("scope") != "facility_self_report" or not data.get("facility_id"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid token scope")
    exp = data.get("exp")
    if not isinstance(exp, int) or datetime.now(timezone.utc).timestamp() >= exp:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Token expired")
    return str(data["facility_id"])


def _to_admin_facility(db: Session, fac: Facility) -> AdminFacilityResponse:
    caps = db.execute(
        select(FacilityCapability.capability_code).where(
            FacilityCapability.facility_id == fac.id,
            FacilityCapability.available.is_(True),
        )
    ).scalars().all()
    return AdminFacilityResponse(
        id=fac.id,
        code=fac.code,
        name=fac.name,
        facility_type=fac.facility_type,
        facility_class=fac.facility_class,
        confidence_tier=fac.confidence_tier,
        district=fac.district,
        address=fac.address,
        pincode=fac.pincode,
        phone=fac.phone,
        is_24x7=fac.is_24x7,
        capabilities=sorted(caps),
        schemes_accepted=sorted(fac.schemes_supported_json or []),
        sources=list(fac.sources_json or []),
        source_url=fac.source_url,
        verified_by=fac.verified_by,
        verified_at=fac.verified_at,
        last_verified=fac.last_verified,
        freshness_color=compute_freshness_color(fac.last_verified),
        hospital_note=fac.hospital_note,
        hospital_reported_at=fac.hospital_reported_at,
    )


def _refresh_index(request: Request, db: Session) -> None:
    index = getattr(request.app.state, "facility_index", None)
    if index is not None:
        index.refresh_from_db(db)


@router.get("/admin/facilities", response_model=list[AdminFacilityResponse])
def list_admin_facilities(
    _principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> list[AdminFacilityResponse]:
    """List all facilities with freshness color and hospital-reported status."""
    rows = db.execute(select(Facility).order_by(Facility.name.asc())).scalars().all()
    return [_to_admin_facility(db, fac) for fac in rows]


@router.put("/admin/facilities/{facility_id}", response_model=AdminFacilityResponse)
def update_facility(
    facility_id: str,
    body: AdminFacilityUpdateRequest,
    request: Request,
    principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> AdminFacilityResponse:
    """Update facility capabilities and phone, always setting last_verified and writing audit log."""
    fac = db.get(Facility, facility_id)
    if fac is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facility not found")

    unknown_caps = [c for c in body.capabilities if c not in ALLOWED_CAPABILITIES]
    if unknown_caps:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Unsupported capabilities: {unknown_caps}",
        )

    now = datetime.now(timezone.utc)
    if body.phone is not None:
        fac.phone = body.phone.strip() or None
    if body.is_24x7 is not None:
        fac.is_24x7 = body.is_24x7
        fac.accepts_108 = body.is_24x7
    fac.last_verified = now

    db.execute(delete(FacilityCapability).where(FacilityCapability.facility_id == fac.id))
    for cap in sorted(set(body.capabilities)):
        db.add(
            FacilityCapability(
                facility_id=fac.id,
                capability_code=cap,
                available=True,
                last_verified=now,
            )
        )

    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.facility_updated",
        payload={
            "facility_id": fac.id,
            "phone": fac.phone,
            "is_24x7": fac.is_24x7,
            "capabilities": sorted(set(body.capabilities)),
            "last_verified": now.isoformat(),
        },
    )
    db.commit()
    db.refresh(fac)
    _refresh_index(request, db)
    return _to_admin_facility(db, fac)


@router.post("/admin/facilities/{facility_id}/verify", response_model=AdminFacilityResponse)
def mark_facility_verified(
    facility_id: str,
    request: Request,
    principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> AdminFacilityResponse:
    """Mark a facility verified with verified_by, verified_at, tier=verified, and audit log."""
    fac = db.get(Facility, facility_id)
    if fac is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facility not found")

    now = datetime.now(timezone.utc)
    verifier = principal.username or principal.subject_id
    fac.verified_by = verifier
    fac.verified_at = now
    fac.last_verified = now
    fac.confidence_tier = "verified"

    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.facility_verified",
        payload={
            "facility_id": fac.id,
            "facility_code": fac.code,
            "verified_by": verifier,
            "verified_at": now.isoformat(),
            "confidence_tier": "verified",
        },
    )
    db.commit()
    db.refresh(fac)
    _refresh_index(request, db)
    return _to_admin_facility(db, fac)


@router.post("/admin/facilities/{facility_id}/hospital-token", response_model=HospitalTokenResponse)
def issue_hospital_update_link(
    facility_id: str,
    request: Request,
    principal: Principal = Depends(require_roles(Role.ADMIN, Role.CLINICIAN)),
    db: Session = Depends(get_db),
) -> HospitalTokenResponse:
    """Issue a signed public link for a hospital to report 24x7 status and bed notes."""
    fac = db.get(Facility, facility_id)
    if fac is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facility not found")

    settings: Settings = request.app.state.settings
    token = create_hospital_update_token(facility_id=fac.id, secret=settings.jwt_secret)
    public_url = f"{settings.public_app_url.rstrip('/')}/hospital-update?token={token}"

    AuditRepository(db).log(
        actor=principal.subject_id,
        actor_role=principal.role.value,
        action="admin.hospital_token_issued",
        payload={"facility_id": fac.id},
        commit=True,
    )
    return HospitalTokenResponse(facility_id=fac.id, token=token, public_url=public_url)


@router.get("/facilities/hospital-update/{token}", response_model=HospitalSelfReportGetResponse)
def get_hospital_self_report_form(
    token: str,
    request: Request,
    db: Session = Depends(get_db),
) -> HospitalSelfReportGetResponse:
    """Public signed-token read endpoint for a hospital's self-update page."""
    settings: Settings = request.app.state.settings
    facility_id = verify_hospital_update_token(token, secret=settings.jwt_secret)
    fac = db.get(Facility, facility_id)
    if fac is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facility not found")
    return HospitalSelfReportGetResponse(
        facility_id=fac.id,
        name=fac.name,
        district=fac.district,
        is_24x7=fac.is_24x7,
        hospital_note=fac.hospital_note,
        hospital_reported_at=fac.hospital_reported_at,
    )


@router.post("/facilities/hospital-update/{token}", response_model=HospitalSelfReportGetResponse)
def submit_hospital_self_report(
    token: str,
    body: HospitalSelfReportUpdateRequest,
    request: Request,
    db: Session = Depends(get_db),
) -> HospitalSelfReportGetResponse:
    """Public signed-token update recording hospital-reported 24x7 and bed note."""
    settings: Settings = request.app.state.settings
    facility_id = verify_hospital_update_token(token, secret=settings.jwt_secret)
    fac = db.get(Facility, facility_id)
    if fac is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Facility not found")

    now = datetime.now(timezone.utc)
    fac.is_24x7 = body.is_24x7
    fac.accepts_108 = body.is_24x7
    fac.hospital_note = body.bed_availability_note.strip() or None
    fac.hospital_reported_at = now

    AuditRepository(db).log(
        actor=f"hospital:{fac.id}",
        actor_role="facility",
        action="facility.hospital_reported",
        payload={
            "facility_id": fac.id,
            "is_24x7": fac.is_24x7,
            "hospital_note": fac.hospital_note,
            "reported_at": now.isoformat(),
        },
    )
    db.commit()
    db.refresh(fac)
    _refresh_index(request, db)
    return HospitalSelfReportGetResponse(
        facility_id=fac.id,
        name=fac.name,
        district=fac.district,
        is_24x7=fac.is_24x7,
        hospital_note=fac.hospital_note,
        hospital_reported_at=fac.hospital_reported_at,
    )
