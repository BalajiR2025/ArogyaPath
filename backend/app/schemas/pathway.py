"""Pydantic v2 schemas for care pathway timeline, reminders, ASHA households, and sync."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class PathwayStepResponse(BaseModel):
    """Serialized care pathway milestone."""

    id: str
    step_type: str
    status: str
    who: str
    actor_role: str
    facility_id: str | None = None
    facility_name: str | None = None
    note: str = ""
    completed_at: datetime | None = None
    created_at: datetime


class ReminderResponse(BaseModel):
    """Serialized follow-up or scheme document reminder."""

    id: str
    due_at: datetime
    channel: str
    message: str
    status: str
    sent_at: datetime | None = None


class FacilityBrief(BaseModel):
    """Summary of recommended facility on a case timeline."""

    id: str
    name: str
    phone: str | None = None
    district: str | None = None


class CaseTimelineResponse(BaseModel):
    """Complete read-only or authenticated case timeline."""

    case_id: str
    current_state: str
    allowed_next_states: list[str]
    triage_level: str | None = None
    reasons: list[str] = Field(default_factory=list)
    recommended_facility: FacilityBrief | None = None
    steps: list[PathwayStepResponse] = Field(default_factory=list)
    reminders: list[ReminderResponse] = Field(default_factory=list)


class PathwayStepCreateRequest(BaseModel):
    """Request to advance a case to the next allowed state."""

    to_state: str = Field(min_length=1, max_length=32)
    facility_id: str | None = None
    facility_name: str | None = None
    note: str = Field(default="", max_length=1000)
    scheme_name: str | None = None


class HouseholdCreateRequest(BaseModel):
    """Create a synthetic household assigned to the authenticated ASHA worker."""

    id: str | None = None
    household_code: str = Field(min_length=1, max_length=64)
    district: str = Field(min_length=1, max_length=64)
    block: str | None = None
    village_or_ward: str | None = None
    income_band: str | None = None
    ration_card_type: str | None = None


class MemberCreateRequest(BaseModel):
    """Add a pseudonymous synthetic member to an ASHA household."""

    id: str | None = None
    pseudonym: str = Field(min_length=1, max_length=64)
    age_years: int | None = Field(default=None, ge=0, le=120)
    sex: str | None = None
    pregnancy_status: str | None = None
    chronic_flags: list[str] = Field(default_factory=list)


class MemberResponse(BaseModel):
    """Serialized household member."""

    id: str
    household_id: str
    pseudonym: str
    age_years: int | None = None
    sex: str | None = None
    pregnancy_status: str | None = None
    chronic_flags: list[str] = Field(default_factory=list)
    latest_case_id: str | None = None
    latest_triage_level: str | None = None


class HouseholdResponse(BaseModel):
    """Serialized household with its members."""

    id: str
    household_code: str
    asha_user_id: str | None = None
    district: str
    block: str | None = None
    village_or_ward: str | None = None
    income_band: str | None = None
    ration_card_type: str | None = None
    members: list[MemberResponse] = Field(default_factory=list)


class OfflineHouseholdSyncItem(BaseModel):
    """Offline-created household item for batch sync."""

    client_id: str = Field(min_length=1, max_length=36)
    household_code: str = Field(min_length=1, max_length=64)
    district: str = Field(min_length=1, max_length=64)
    block: str | None = None
    village_or_ward: str | None = None
    income_band: str | None = None
    ration_card_type: str | None = None


class OfflineMemberSyncItem(BaseModel):
    """Offline-created member item for batch sync."""

    client_id: str = Field(min_length=1, max_length=36)
    household_id: str = Field(min_length=1, max_length=36)
    pseudonym: str = Field(min_length=1, max_length=64)
    age_years: int | None = Field(default=None, ge=0, le=120)
    sex: str | None = None
    pregnancy_status: str | None = None
    chronic_flags: list[str] = Field(default_factory=list)


class OfflineTriageCaseSyncItem(BaseModel):
    """Offline-created triage case evaluated by rules+keywords."""

    client_id: str = Field(min_length=1, max_length=36)
    member_id: str | None = None
    language: str = "ta"
    raw_input: str = Field(min_length=1, max_length=2000)
    final_level: Literal["RED", "AMBER", "GREEN"]
    reasons: list[str] = Field(default_factory=list)
    rule_hits: list[dict[str, Any]] = Field(default_factory=list)
    created_at: datetime | None = None


class SyncBatchRequest(BaseModel):
    """Batch of offline-created records submitted by an ASHA worker."""

    households: list[OfflineHouseholdSyncItem] = Field(default_factory=list)
    members: list[OfflineMemberSyncItem] = Field(default_factory=list)
    triage_cases: list[OfflineTriageCaseSyncItem] = Field(default_factory=list)


class SyncItemResult(BaseModel):
    """Outcome for a single synced offline record."""

    client_id: str
    entity_type: Literal["household", "member", "triage_case"]
    status: Literal["created", "already_synced", "conflict"]
    reason: str | None = None


class SyncBatchResponse(BaseModel):
    """Idempotent sync summary with explicit conflict reporting."""

    results: list[SyncItemResult]
    created_count: int
    already_synced_count: int
    conflict_count: int
