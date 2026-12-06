"""Pydantic v2 schemas for consent recording."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ConsentCreateRequest(BaseModel):
    """Request payload for recording patient or user consent."""

    purpose: str = Field(default="triage_navigation", min_length=1, max_length=64)
    text_version: str = Field(min_length=1, max_length=32)
    granted: bool = True


class ConsentResponse(BaseModel):
    """Persisted consent record returned to the caller."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    subject_id: str
    subject_type: str
    purpose: str
    text_version: str
    granted: bool
    created_at: datetime
