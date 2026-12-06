"""Pydantic v2 API request and response schemas for triage sessions."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.core.security_middleware import sanitize_user_text
from app.triage.schemas import TriageLevel


class TriageStartRequest(BaseModel):
    """Input payload for starting a new triage session."""

    text: str = Field(min_length=1, max_length=2000)

    @field_validator("text", mode="before")
    @classmethod
    def _sanitize_text(cls, value: object) -> object:
        return sanitize_user_text(value) if isinstance(value, str) else value
    language: Literal["en", "ta", "tg"] = "en"
    age_years: float | None = Field(default=None, ge=0, le=120)
    sex: Literal["f", "m", "other", "unknown"] = "unknown"
    pregnant: bool | None = None
    duration_hours: float | None = Field(default=None, ge=0)
    severity: Literal["mild", "moderate", "severe", "unknown"] = "unknown"
    member_id: str | None = None


class ClarifyingAnswerItem(BaseModel):
    """Single yes/no answer to an open clarifying question."""

    question_id: str = Field(min_length=1)
    answer: bool


class TriageAnswerRequest(BaseModel):
    """Payload submitting one or more clarifying answers for a triage session."""

    answers: list[ClarifyingAnswerItem] = Field(min_length=1, max_length=3)


class RuleHitSummary(BaseModel):
    """Rule ID, version, and level recorded for a triage session."""

    rule_id: str
    version: int
    level: TriageLevel
    escalated_for_high_risk: bool = False


class OpenQuestionSummary(BaseModel):
    """Clarifying yes/no question returned to the caller."""

    id: str
    ontology_id: str
    question_en: str
    question_ta: str
    max_potential_level: TriageLevel


class TriageResultResponse(BaseModel):
    """API response for POST /triage/start, POST /triage/{id}/answer, and GET /triage/{id}/result."""

    session_id: str
    case_id: str
    level: TriageLevel
    reasons: list[str]
    rule_hits: list[RuleHitSummary]
    open_questions: list[OpenQuestionSummary]
    llm_used: bool
    llm_status: str
    draft_rules_used: bool = False
    latency_ms: dict[str, float]
    created_at: datetime
