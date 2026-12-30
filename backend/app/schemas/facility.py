"""Pydantic v2 API response schemas for facilities, directory search, and emergency lookup."""

from datetime import datetime

from pydantic import BaseModel, Field

from app.facilities.need_mapper import FacilityNeed
from app.facilities.recommender import FacilityRecommendation
from app.triage.schemas import TriageLevel


class FacilityDetailResponse(BaseModel):
    """Detailed facility metadata returned by GET /facilities/{id} and /facilities/directory."""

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
    lat: float
    lon: float
    is_24x7: bool
    is_major: bool = False
    accepts_108: bool
    capabilities: list[str] = Field(default_factory=list)
    schemes_accepted: list[str] = Field(default_factory=list)
    sources: list[dict[str, str]] = Field(default_factory=list)
    source_url: str | None = None
    verified_by: str | None = None
    verified_at: datetime | None = None
    last_verified: datetime
    is_stale: bool = False


class FacilityDirectoryResponse(BaseModel):
    """Filtered directory search response for Find Hospitals."""

    total: int
    facilities: list[FacilityDetailResponse] = Field(default_factory=list)


class EmergencyNearestResponse(BaseModel):
    """Fast in-memory response returned by GET /emergency/nearest."""

    level: TriageLevel = TriageLevel.RED
    need: FacilityNeed = "general"
    fallback_used: bool = False
    fallback_message: str | None = None
    elapsed_ms: float
    recommendations: list[FacilityRecommendation] = Field(default_factory=list)
    mapped_call_to_confirm: list[FacilityRecommendation] = Field(default_factory=list)
