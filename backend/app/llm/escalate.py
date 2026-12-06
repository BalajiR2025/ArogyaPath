"""Escalate-only LLM safety check returning missed ontology danger-sign IDs only."""

import time

from pydantic import BaseModel, ConfigDict, Field

from app.llm.base import DEFAULT_TIMEOUT_SECONDS, LLMProvider
from app.llm.extraction import build_compact_ontology_text
from app.llm.prompts import render_prompt
from app.llm.redaction import redact_pii
from app.triage.engine import evaluate_rules
from app.triage.loader import load_ontology, load_rules
from app.triage.schemas import Features, PresenceState, RuleHitResult, RuleSpec, TriageLevel


class MissedDangerSign(BaseModel):
    """Single missed danger-sign ID suggested by the escalate-only LLM check."""

    model_config = ConfigDict(extra="ignore")

    ontology_id: str = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)
    rationale: str = ""


class LLMEscalationSchema(BaseModel):
    """Schema for escalate-only LLM response (cannot return a triage level)."""

    model_config = ConfigDict(extra="ignore")

    missed_danger_signs: list[MissedDangerSign] = Field(default_factory=list)


class EscalationResult(BaseModel):
    """Deterministic re-evaluation result after applying LLM-suggested danger signs."""

    accepted_danger_signs: list[MissedDangerSign] = Field(default_factory=list)
    ignored_ids: list[str] = Field(default_factory=list)
    escalation_level: TriageLevel = TriageLevel.GREEN
    escalation_hits: list[RuleHitResult] = Field(default_factory=list)
    escalation_reasons: list[str] = Field(default_factory=list)
    latency_ms: float = 0.0


def run_escalate_only_check(
    raw_text: str,
    *,
    features: Features,
    current_level: TriageLevel,
    current_rule_hits: list[RuleHitResult],
    llm_provider: LLMProvider,
    rules: list[RuleSpec] | None = None,
    min_confidence: float = 0.5,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> EscalationResult:
    """Ask LLM only for missed danger-sign IDs and map them through deterministic rules."""
    start = time.perf_counter()
    redacted = redact_pii(raw_text)
    valid_ids = {item.id for item in load_ontology().items}
    loaded_rules = rules if rules is not None else load_rules()

    hit_ids = [f"{h.rule_id}@v{h.version}" for h in current_rule_hits]
    rule_summary = f"current_level={current_level.value}; rule_hits={hit_ids}"

    prompt = render_prompt(
        "escalate_v1.txt",
        ontology_compact=build_compact_ontology_text(),
        rule_summary=rule_summary,
        user_text=redacted,
    )
    raw = llm_provider.generate_json(prompt, LLMEscalationSchema, timeout=timeout)

    accepted: list[MissedDangerSign] = []
    ignored: list[str] = []
    escalated_symptoms = dict(features.symptoms)

    for sign in raw.missed_danger_signs:
        if sign.ontology_id not in valid_ids:
            ignored.append(sign.ontology_id)
            continue
        if sign.confidence < min_confidence:
            continue
        accepted.append(sign)
        escalated_symptoms[sign.ontology_id] = PresenceState.PRESENT

    if not accepted:
        return EscalationResult(
            accepted_danger_signs=[],
            ignored_ids=ignored,
            escalation_level=TriageLevel.GREEN,
            latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
        )

    escalated_features = features.model_copy(update={"symptoms": escalated_symptoms})
    esc_level, esc_hits, esc_reasons = evaluate_rules(escalated_features, rules=loaded_rules)

    return EscalationResult(
        accepted_danger_signs=accepted,
        ignored_ids=ignored,
        escalation_level=esc_level,
        escalation_hits=esc_hits,
        escalation_reasons=esc_reasons,
        latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
    )
