"""Pydantic v2 schemas for doctor dashboard case review and blind vignette labelling."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field

FeedbackJudgment = Literal["agree", "should_be_higher", "should_be_lower"]
TriageLevelLiteral = Literal["RED", "AMBER", "GREEN"]


class RuleHitSummary(BaseModel):
    """Minimal fired-rule summary shown in clinician case review."""

    rule_code: str
    rule_version: int
    severity: str


class ClinicianFeedbackResponse(BaseModel):
    """Stored clinician feedback on an anonymised triage session."""

    id: str
    triage_session_id: str
    judgment: FeedbackJudgment
    comment: str | None = None
    updated_at: datetime


class ClinicianCaseItem(BaseModel):
    """Anonymised triage session view for doctor review (no subject/patient identifiers)."""

    session_id: str
    session_ref: str
    language: str
    raw_input: str
    extracted_symptoms: dict[str, Any]
    rules_fired: list[RuleHitSummary]
    final_level: str
    created_at: datetime
    my_feedback: ClinicianFeedbackResponse | None = None


class CaseFeedbackRequest(BaseModel):
    """Doctor feedback payload for an anonymised triage session."""

    judgment: FeedbackJudgment
    comment: str | None = Field(default=None, max_length=1000)


class BlindVignetteItem(BaseModel):
    """Test vignette shown strictly WITHOUT system output, gold label, or category hints."""

    id: str
    language: str
    text: str
    age_group: str
    sex: str
    pregnant: bool | None = None
    my_label: TriageLevelLiteral | None = None
    my_comment: str | None = None


class VignetteQueueResponse(BaseModel):
    """Blind vignette labelling queue with progress counter."""

    total_count: int
    labelled_count: int
    items: list[BlindVignetteItem]


class VignetteLabelRequest(BaseModel):
    """Clinician blind label submission."""

    chosen_level: TriageLevelLiteral
    comment: str | None = Field(default=None, max_length=1000)


class VignetteLabelResponse(BaseModel):
    """Persisted clinician blind vignette label."""

    vignette_id: str
    chosen_level: TriageLevelLiteral
    comment: str | None = None
    labelled_count: int
    total_count: int
    updated_at: datetime
