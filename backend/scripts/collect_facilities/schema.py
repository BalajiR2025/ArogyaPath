"""Shared Pydantic models, capability normalization, and tier logic for facility collectors."""

from datetime import datetime, timedelta, timezone
from typing import Literal

from pydantic import BaseModel, Field

FacilityClass = Literal[
    "medical_college",
    "multispeciality_hospital",
    "general_hospital",
    "nursing_home",
    "chc",
    "phc",
    "clinic",
]

ConfidenceTier = Literal["verified", "listed", "mapped"]

# Official / structured speciality keyword -> canonical capability code (NEVER applied to facility names).
SPECIALITY_TO_CAPABILITY: dict[str, str] = {
    "emergency": "emergency",
    "casualty": "emergency",
    "trauma": "trauma",
    "orthopaedics": "trauma",
    "burns": "trauma",
    "maternity": "maternity",
    "obstetrics": "maternity",
    "gynaecology": "maternity",
    "gynecology": "maternity",
    "cemonc": "cemonc",
    "paediatric": "paediatric",
    "pediatric": "paediatric",
    "pediatrics": "paediatric",
    "paediatrics": "paediatric",
    "neonatology": "paediatric",
    "icu": "icu",
    "critical_care": "icu",
    "critical care": "icu",
    "cardiology": "cardiology",
    "cardiac": "cardiology",
    "cardiac surgery": "cardiology",
    "neurology": "neurology",
    "neurosurgery": "neurology",
    "pulmonology": "respiratory",
    "respiratory": "respiratory",
    "toxicology": "toxicology",
    "poison": "toxicology",
    "dialysis": "dialysis",
    "nephrology": "dialysis",
    "blood_bank": "blood_bank",
    "blood bank": "blood_bank",
    "ambulance": "ambulance",
    "general_surgery": "surgery",
    "general surgery": "surgery",
    "surgery": "surgery",
    "general_medicine": "general_medicine",
    "general medicine": "general_medicine",
    "internal medicine": "general_medicine",
    "opd": "opd_clinic",
    "opd_clinic": "opd_clinic",
}


class SourceRecord(BaseModel):
    """Provenance record for a facility data source."""

    name: str = Field(min_length=1)
    url: str = Field(min_length=1)
    retrieved_at: str = Field(min_length=1)


class RawFacilityCandidate(BaseModel):
    """Normalized intermediate facility record emitted by each source collector."""

    name: str = Field(min_length=1)
    facility_class: FacilityClass = "clinic"
    facility_type: str = "clinic"
    district: str = Field(min_length=1)
    address: str = ""
    pincode: str = ""
    phone: str = ""
    lat: float = Field(ge=-90.0, le=90.0)
    lon: float = Field(ge=-180.0, le=180.0)
    open_24x7: bool = False
    is_major: bool = False
    capabilities: list[str] = Field(default_factory=list)
    schemes_accepted: list[str] = Field(default_factory=list)
    sources: list[SourceRecord] = Field(min_length=1)
    official_list_named_speciality: bool = False
    verified_by: str | None = None
    verified_at: datetime | None = None
    last_verified: datetime


def map_specialities_to_capabilities(raw_specialities: list[str]) -> list[str]:
    """Map explicit structured speciality strings to canonical capability codes."""
    caps: list[str] = []
    for item in raw_specialities:
        low = item.strip().lower().replace("-", "_")
        if not low:
            continue
        for key, cap in SPECIALITY_TO_CAPABILITY.items():
            if key in low and cap not in caps:
                caps.append(cap)
    return caps


def assign_confidence_tier(
    *,
    verified_by: str | None,
    verified_at: datetime | None,
    official_list_named_speciality: bool,
    now: datetime | None = None,
) -> ConfidenceTier:
    """Assign tier strictly: verified (<=90d + verified_by), listed (official speciality), else mapped."""
    ref = now or datetime.now(timezone.utc)
    if ref.tzinfo is None:
        ref = ref.replace(tzinfo=timezone.utc)
    if verified_by and verified_by.strip() and verified_at is not None:
        vat = (
            verified_at.replace(tzinfo=timezone.utc)
            if verified_at.tzinfo is None
            else verified_at.astimezone(timezone.utc)
        )
        if (ref - vat) <= timedelta(days=90):
            return "verified"
    if official_list_named_speciality:
        return "listed"
    return "mapped"
