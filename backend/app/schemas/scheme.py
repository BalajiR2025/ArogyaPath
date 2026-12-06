"""Pydantic v2 API schemas for scheme eligibility, RAG Q&A, and checklists."""

from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.security_middleware import sanitize_user_text
from app.schemes.eligibility import EligibilityVerdict


class SchemeEligibilityResponse(BaseModel):
    """Response from POST /schemes/eligibility."""

    results: list[EligibilityVerdict]


class SchemeAskRequest(BaseModel):
    """Request payload for POST /schemes/ask."""

    question: str = Field(min_length=1, max_length=1000)
    language: Literal["en", "ta"] = "en"
    scheme_code: str | None = None

    @field_validator("question", mode="before")
    @classmethod
    def _sanitize_question(cls, value: object) -> object:
        return sanitize_user_text(value) if isinstance(value, str) else value


class SchemeChecklistResponse(BaseModel):
    """Document checklist and source verification info for a scheme."""

    scheme_id: str
    scheme_name: str
    scheme_name_ta: str | None = None
    level: Literal["central", "state"]
    documents_required: list[str]
    how_to_apply: str
    source_url: str
    last_verified: str
    status: str
