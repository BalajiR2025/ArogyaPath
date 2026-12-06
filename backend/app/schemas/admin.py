"""Pydantic v2 schemas for admin/clinician portal endpoints."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.security_middleware import sanitize_user_text
from app.triage.schemas import TriageLevel


class RuleVersionResponse(BaseModel):
    """Single versioned rule row."""

    id: str
    rule_code: str
    version: int
    status: str
    severity: str
    title: str
    yaml_body: str
    approved_by_user_id: str | None = None
    reviewer_username: str | None = None
    approved_at: datetime | None = None
    created_at: datetime


class RuleVersionsDiffResponse(BaseModel):
    """Version history and unified diff for a rule_code."""

    rule_code: str
    versions: list[RuleVersionResponse]
    diff_from_version: int | None = None
    diff_to_version: int | None = None
    unified_diff: str = ""


class RuleUpsertRequest(BaseModel):
    """Admin edit payload creating a new draft version of a rule."""

    rule_code: str | None = None
    yaml_body: str = Field(min_length=1)


class RuleTestRequest(BaseModel):
    """Dry-run sample text through a candidate YAML rule."""

    yaml_body: str = Field(min_length=1)
    text: str = Field(min_length=1, max_length=2000)
    age_years: float | None = Field(default=None, ge=0, le=120)
    sex: Literal["f", "m", "other", "unknown"] = "unknown"
    pregnant: bool | None = None


class RuleTestResponse(BaseModel):
    """Result of testing a single candidate rule against sample text."""

    valid: bool
    rule_id: str | None = None
    fired: bool = False
    level: TriageLevel = TriageLevel.GREEN
    matched_symptoms: list[str] = Field(default_factory=list)
    error: str | None = None


class AdminFacilityResponse(BaseModel):
    """Facility record with tier, sources, freshness color, and hospital self-reported status."""

    id: str
    code: str
    name: str
    facility_type: str
    facility_class: str = "clinic"
    confidence_tier: str = "mapped"
    district: str
    address: str | None = None
    pincode: str | None = None
    phone: str | None = None
    is_24x7: bool
    capabilities: list[str]
    schemes_accepted: list[str] = Field(default_factory=list)
    sources: list[dict[str, str]] = Field(default_factory=list)
    source_url: str | None = None
    verified_by: str | None = None
    verified_at: datetime | None = None
    last_verified: datetime
    freshness_color: Literal["green", "amber", "red"]
    hospital_note: str | None = None
    hospital_reported_at: datetime | None = None


class AdminFacilityUpdateRequest(BaseModel):
    """Admin update for facility phone, 24x7 status, and capabilities."""

    phone: str | None = None
    is_24x7: bool | None = None
    capabilities: list[str] = Field(min_length=1)


class HospitalTokenResponse(BaseModel):
    """Signed public link for hospital self-reporting."""

    facility_id: str
    token: str
    public_url: str


class HospitalSelfReportGetResponse(BaseModel):
    """Current facility status returned to the signed hospital self-report page."""

    facility_id: str
    name: str
    district: str
    is_24x7: bool
    hospital_note: str | None = None
    hospital_reported_at: datetime | None = None


class HospitalSelfReportUpdateRequest(BaseModel):
    """Hospital-reported 24x7 and bed-availability note."""

    is_24x7: bool
    bed_availability_note: str = Field(default="", max_length=500)

    @field_validator("bed_availability_note", mode="before")
    @classmethod
    def _sanitize_note(cls, value: object) -> object:
        return sanitize_user_text(value) if isinstance(value, str) else value


class SchemeDocSummaryResponse(BaseModel):
    """Uploaded/indexed official scheme document summary."""

    scheme_code: str
    doc_title: str
    source_url: str
    last_verified: datetime
    chunk_count: int
