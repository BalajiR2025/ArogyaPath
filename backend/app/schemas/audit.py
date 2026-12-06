"""Pydantic v2 schemas for audit log inspection."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict


class AuditEntryResponse(BaseModel):
    """Serialized audit log record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_id: str
    actor_role: str
    action: str
    payload_json: str
    prev_hash: str
    payload_hash: str
    created_at: datetime


class AuditVerificationResponse(BaseModel):
    """Audit chain integrity check summary."""

    valid: bool
    checked_count: int
    broken_at_id: int | None = None
    reason: str | None = None
