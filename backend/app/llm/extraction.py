"""Schema-validated LLM symptom extraction with PII redaction and closed-ontology filtering."""

from functools import lru_cache
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.llm.base import DEFAULT_TIMEOUT_SECONDS, LLMProvider
from app.llm.prompts import render_prompt
from app.llm.redaction import redact_pii
from app.triage.loader import load_ontology
from app.triage.schemas import PresenceState


class ExtractedSymptomItem(BaseModel):
    """Single symptom extraction entry emitted by the LLM."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1)
    state: PresenceState


class LLMExtractionSchema(BaseModel):
    """Strict JSON schema required from the extraction LLM prompt."""

    model_config = ConfigDict(extra="forbid")

    symptoms: list[ExtractedSymptomItem] = Field(default_factory=list)
    duration_hours: float | None = Field(default=None, ge=0)
    severity: Literal["mild", "moderate", "severe", "unknown"] = "unknown"
    unmapped: list[str] = Field(default_factory=list)


class ExtractionResult(BaseModel):
    """Validated extraction partitioned into closed ontology IDs and unmapped terms."""

    symptoms: dict[str, PresenceState] = Field(default_factory=dict)
    duration_hours: float | None = None
    severity: Literal["mild", "moderate", "severe", "unknown"] = "unknown"
    unmapped: list[str] = Field(default_factory=list)
    redacted_text: str
    latency_ms: float = 0.0


@lru_cache
def build_compact_ontology_text() -> str:
    """Build a compact id: label_en representation of the closed ontology."""
    ontology = load_ontology()
    return "\n".join(f"- {item.id}: {item.label_en}" for item in ontology.items)


def extract_symptoms(
    normalised_text: str,
    *,
    llm_provider: LLMProvider,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> ExtractionResult:
    """Extract structured symptoms from PII-redacted normalised text into closed ontology."""
    start = time.perf_counter()
    redacted = redact_pii(normalised_text)
    ontology = load_ontology()
    valid_ids = {item.id for item in ontology.items}

    prompt = render_prompt(
        "extract_v1.txt",
        ontology_compact=build_compact_ontology_text(),
        user_text=redacted,
    )
    raw = llm_provider.generate_json(prompt, LLMExtractionSchema, timeout=timeout)

    mapped_symptoms: dict[str, PresenceState] = {}
    unmapped = list(raw.unmapped)

    for item in raw.symptoms:
        if item.id not in valid_ids:
            if item.id not in unmapped:
                unmapped.append(item.id)
            continue
        existing = mapped_symptoms.get(item.id)
        if existing == PresenceState.PRESENT:
            continue
        mapped_symptoms[item.id] = item.state

    return ExtractionResult(
        symptoms=mapped_symptoms,
        duration_hours=raw.duration_hours,
        severity=raw.severity,
        unmapped=unmapped,
        redacted_text=redacted,
        latency_ms=round((time.perf_counter() - start) * 1000.0, 2),
    )
