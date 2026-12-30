"""Pydantic v2 schemas for the deterministic triage ontology, rules, and engine."""

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class PresenceState(StrEnum):
    """Tri-state symptom presence supporting negation awareness."""

    PRESENT = "present"
    ABSENT = "absent"
    UNKNOWN = "unknown"


class TriageLevel(StrEnum):
    """Ordered triage severity levels."""

    GREEN = "GREEN"
    AMBER = "AMBER"
    RED = "RED"


LEVEL_RANK: dict[TriageLevel, int] = {
    TriageLevel.GREEN: 0,
    TriageLevel.AMBER: 1,
    TriageLevel.RED: 2,
}


def max_level(*levels: TriageLevel | None) -> TriageLevel:
    """Return the highest severity level among non-None inputs (Invariant I1)."""
    present = [lvl for lvl in levels if lvl is not None]
    if not present:
        return TriageLevel.GREEN
    return max(present, key=lambda lvl: LEVEL_RANK[lvl])


class LocalizedTerm(BaseModel):
    """Non-English term annotated with native-speaker review status."""

    term: str = Field(min_length=1)
    review: Literal["needed", "verified"] = "needed"


class LocalizedLabel(BaseModel):
    """Localized display label with review status."""

    text: str = Field(min_length=1)
    review: Literal["needed", "verified"] = "needed"


class OntologyItem(BaseModel):
    """Single closed-ontology symptom or clinical context flag."""

    id: str = Field(min_length=1, pattern=r"^[a-z0-9_]+$")
    label_en: str = Field(min_length=1)
    label_ta: LocalizedLabel
    synonyms_en: list[str] = Field(default_factory=list)
    synonyms_ta: list[LocalizedTerm] = Field(default_factory=list)
    synonyms_tanglish: list[LocalizedTerm] = Field(default_factory=list)
    body_system: str = Field(min_length=1)
    allowed_states: list[PresenceState] = Field(
        default_factory=lambda: [
            PresenceState.PRESENT,
            PresenceState.ABSENT,
            PresenceState.UNKNOWN,
        ]
    )


class OntologyDocument(BaseModel):
    """Root schema for ontology.yaml."""

    version: int = 1
    states: list[PresenceState]
    items: list[OntologyItem]

    @model_validator(mode="after")
    def _validate_unique_ids(self) -> "OntologyDocument":
        ids = [item.id for item in self.items]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate ontology item ids found")
        return self


class KeywordEntry(BaseModel):
    """Keyword/phrase group mapped to a closed ontology ID."""

    id: str = Field(min_length=1)
    ontology_id: str = Field(min_length=1)
    level: TriageLevel
    phrases_en: list[str] = Field(default_factory=list)
    phrases_ta: list[LocalizedTerm] = Field(default_factory=list)
    phrases_tanglish: list[LocalizedTerm] = Field(default_factory=list)


class KeywordsDocument(BaseModel):
    """Root schema for keywords.yaml."""

    version: int = 1
    negation_cues_en: list[str] = Field(default_factory=list)
    negation_cues_ta: list[LocalizedTerm] = Field(default_factory=list)
    negation_cues_tanglish: list[LocalizedTerm] = Field(default_factory=list)
    entries: list[KeywordEntry]


class DurationCondition(BaseModel):
    """Optional duration threshold for a triage rule."""

    min_hours: float | None = Field(default=None, ge=0)
    max_hours: float | None = Field(default=None, ge=0)


class RuleWhen(BaseModel):
    """Deterministic predicate block for a YAML triage rule."""

    age_group: Literal["any", "infant_under_3m", "under_5", "child", "adult", "over_60"] = "any"
    sex: Literal["any", "f", "m", "other"] = "any"
    pregnant: bool | None = None
    all_symptoms: list[str] = Field(default_factory=list)
    any_symptom: list[str] = Field(default_factory=list)
    duration: DurationCondition | None = None
    severity: Literal["any", "mild", "moderate", "severe"] = "any"
    escalate_if_high_risk: bool = False


class RuleSpec(BaseModel):
    """Schema for a single deterministic red/amber/green triage rule."""

    id: str = Field(min_length=1)
    category: str = Field(min_length=1)
    when: RuleWhen
    level: TriageLevel
    message_en: str = Field(min_length=1)
    message_ta: LocalizedLabel
    source: str = Field(min_length=1)
    reviewed_by: str | None = None
    status: Literal["draft", "in_review", "pending_review", "approved", "retired"] = "draft"
    version: int = Field(default=1, ge=1)


class RulesDocument(BaseModel):
    """Root schema for a category rules YAML file."""

    category: str = Field(min_length=1)
    rules: list[RuleSpec]


class Features(BaseModel):
    """Structured clinical features passed to the deterministic triage engine."""

    age_years: float | None = Field(default=None, ge=0, le=120)
    sex: Literal["f", "m", "other", "unknown"] = "unknown"
    pregnant: bool | None = None
    duration_hours: float | None = Field(default=None, ge=0)
    severity: Literal["mild", "moderate", "severe", "unknown"] = "unknown"
    symptoms: dict[str, PresenceState] = Field(default_factory=dict)
    extraction_complete: bool = True

    def get_state(self, ontology_id: str) -> PresenceState:
        """Return present/absent/unknown for an ontology ID."""
        return self.symptoms.get(ontology_id, PresenceState.UNKNOWN)


class KeywordMatchResult(BaseModel):
    """Result of accent-tolerant, negation-aware keyword matching."""

    level: TriageLevel
    matched_entry_ids: list[str] = Field(default_factory=list)
    present_symptoms: list[str] = Field(default_factory=list)
    absent_symptoms: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)


class RuleHitResult(BaseModel):
    """Metadata for a rule that fired during evaluation."""

    rule_id: str
    version: int
    category: str
    base_level: TriageLevel
    effective_level: TriageLevel
    escalated_for_high_risk: bool = False
    message_en: str
    message_ta: str


class ClarifyingQuestion(BaseModel):
    """Clarifying question mapped to an ontology symptom or clinical feature."""

    id: str
    ontology_id: str
    question_en: str
    question_ta: LocalizedLabel
    max_potential_level: TriageLevel
    complaint_area: str = "general"
    answer_type: Literal["yes_no", "choice", "duration", "free_text"] = "yes_no"
    informs_rules: list[str] = Field(default_factory=list)
    is_red_flag: bool = False
    rephrased_text: str | None = None
    clarification_retry: bool = False


class TriageEvaluation(BaseModel):
    """Complete deterministic triage output (without LLM)."""

    level: TriageLevel
    rules_level: TriageLevel
    keywords_level: TriageLevel
    rule_hits: list[RuleHitResult] = Field(default_factory=list)
    matched_keyword_ids: list[str] = Field(default_factory=list)
    reasons: list[str] = Field(default_factory=list)
    open_questions: list[ClarifyingQuestion] = Field(default_factory=list)
    extraction_complete: bool
