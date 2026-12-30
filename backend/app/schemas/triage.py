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
    """Single chip or free-text answer to an open clarifying question."""

    question_id: str = Field(min_length=1)
    answer: bool | None = None
    free_text: str | None = Field(default=None, max_length=1000)
    duration_hours: float | None = Field(default=None, ge=0)

    @field_validator("free_text", mode="before")
    @classmethod
    def _sanitize_free_text(cls, value: object) -> object:
        return sanitize_user_text(value) if isinstance(value, str) else value


class TriageAnswerRequest(BaseModel):
    """Payload submitting one or more clarifying answers for a triage session."""

    answers: list[ClarifyingAnswerItem] = Field(min_length=1, max_length=8)


class RuleHitSummary(BaseModel):
    """Rule ID, version, and level recorded for a triage session."""

    rule_id: str
    version: int
    level: TriageLevel
    escalated_for_high_risk: bool = False


class OpenQuestionSummary(BaseModel):
    """Clarifying question returned to the caller."""

    id: str
    ontology_id: str
    question_en: str
    question_ta: str
    max_potential_level: TriageLevel
    complaint_area: str = "general"
    answer_type: Literal["yes_no", "choice", "duration", "free_text"] = "yes_no"
    informs_rules: list[str] = Field(default_factory=list)
    is_red_flag: bool = False
    rephrased_text: str | None = None
    clarification_retry: bool = False


class StructuredAdviceSummary(BaseModel):
    """Doctor-reviewable structured final advice sections."""

    complaint_area: str = "general"
    review: Literal["needed", "approved"] = "needed"
    what_i_understood: str
    level_and_why: str
    what_to_do_now: str
    warning_signs: str
    when_to_go_to_hospital: str
    facility_type: str
    home_care: str | None = None


class TriageResultResponse(BaseModel):
    """API response for POST /triage/start, /answer, /undo, and GET /result."""

    session_id: str
    case_id: str
    level: TriageLevel
    reasons: list[str]
    rule_hits: list[RuleHitSummary]
    open_questions: list[OpenQuestionSummary]
    understood_summary: dict[str, str] = Field(default_factory=dict)
    advice: StructuredAdviceSummary | None = None
    questions_asked_count: int = 0
    max_questions: int = 8
    can_undo: bool = False
    detected_areas: list[str] = Field(default_factory=list)
    llm_used: bool
    llm_status: str
    draft_rules_used: bool = False
    latency_ms: dict[str, float]
    created_at: datetime


class TriageRouteRequest(BaseModel):
    """First-message routing request."""

    text: str = Field(min_length=1, max_length=2000)
    language: Literal["en", "ta", "tg"] = "en"

    @field_validator("text", mode="before")
    @classmethod
    def _sanitize_route_text(cls, value: object) -> object:
        return sanitize_user_text(value) if isinstance(value, str) else value


class TriageRouteResponse(BaseModel):
    """Intent classification result for the first message."""

    intent: Literal["symptom", "scheme_question", "hospital_search", "general_health_info", "other"]
    target_route: str | None = None
    neutral_reply_en: str | None = None
    neutral_reply_ta: str | None = None
    matched_cues: list[str] = Field(default_factory=list)
