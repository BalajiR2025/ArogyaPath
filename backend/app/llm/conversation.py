"""Bounded LLM helpers for choosing/rephrasing candidate questions and parsing free-text answers."""

import json
import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from app.llm.base import DEFAULT_TIMEOUT_SECONDS, LLMError, LLMProvider
from app.llm.extraction import build_compact_ontology_text
from app.llm.prompts import render_prompt
from app.llm.redaction import redact_pii
from app.triage.keywords import match_keywords, normalize_text
from app.triage.loader import load_ontology
from app.triage.schemas import ClarifyingQuestion, PresenceState


class QuestionSelectSchema(BaseModel):
    """Strict schema preventing the LLM from inventing question IDs outside candidates."""

    model_config = ConfigDict(extra="ignore")

    chosen_question_id: str = Field(min_length=1)
    rephrased_question: str = ""


class ParsedSymptomPair(BaseModel):
    """Additional ontology symptom extracted from a free-text reply."""

    model_config = ConfigDict(extra="ignore")

    id: str = Field(min_length=1)
    state: PresenceState


class FreeTextAnswerSchema(BaseModel):
    """Schema-validated LLM mapping of a user's free-text reply."""

    model_config = ConfigDict(extra="ignore")

    state: PresenceState = PresenceState.UNKNOWN
    duration_hours: float | None = Field(default=None, ge=0)
    additional_symptoms: list[ParsedSymptomPair] = Field(default_factory=list)


YES_TOKENS = frozenset(
    {
        "yes", "y", "yeah", "yep", "true", "present", "have", "having",
        "irukku", "iruku", "aama", "aamaam", "ama", "varuthu", "varudhu", "ulathu", "ullathu",
        "ஆம்", "ஆமாம்", "உள்ளது", "இருக்கு", "வருகிறது",
    }
)
NO_TOKENS = frozenset(
    {
        "no", "n", "nope", "none", "never", "false", "absent", "not",
        "illa", "illai", "ille", "kidayathu", "kidaiyathu", "kedayathu",
        "இல்லை", "இல்ல", "கிடையாது",
    }
)
DURATION_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(h|hr|hrs|hour|hours|d|day|days|w|week|weeks|மணி|நாள்|நாளா|நாட்கள்|வாரம்)",
    flags=re.IGNORECASE,
)


def select_or_rephrase_question(
    candidates: list[ClarifyingQuestion],
    *,
    language: str,
    raw_text: str,
    llm_provider: LLMProvider | None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[list[ClarifyingQuestion], bool]:
    """Let LLM pick/rephrase ONLY among library candidates; fallback deterministically on any error."""
    if not candidates or llm_provider is None:
        return candidates, False

    top_candidates = candidates[:5]
    candidate_ids = {c.id for c in top_candidates}
    payload = [
        {
            "id": c.id,
            "ontology_feature": c.ontology_id,
            "text_en": c.question_en,
            "text_ta": c.question_ta.text,
        }
        for c in top_candidates
    ]
    prompt = render_prompt(
        "question_select_v1.txt",
        language=language,
        user_text=redact_pii(raw_text),
        candidates_json=json.dumps(payload, ensure_ascii=False),
    )
    try:
        out = llm_provider.generate_json(prompt, QuestionSelectSchema, timeout=timeout)
    except LLMError:
        return candidates, True

    if out.chosen_question_id not in candidate_ids:
        # Never allow LLM to inject or pick an out-of-library question ID
        return candidates, False

    chosen = next(c for c in top_candidates if c.id == out.chosen_question_id)
    rephrased = out.rephrased_question.strip()
    if rephrased:
        chosen = chosen.model_copy(update={"rephrased_text": rephrased})
    rest = [c for c in candidates if c.id != chosen.id]
    return [chosen, *rest], False


def _deterministic_parse_duration(text: str) -> float | None:
    m = DURATION_RE.search(text)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2).lower()
    if unit.startswith(("d", "நா")):
        return round(val * 24.0, 2)
    if unit.startswith(("w", "வா")):
        return round(val * 168.0, 2)
    return round(val, 2)


def parse_free_text_answer(
    reply_text: str,
    *,
    question: ClarifyingQuestion,
    llm_provider: LLMProvider | None,
    timeout: float = DEFAULT_TIMEOUT_SECONDS,
) -> tuple[PresenceState, float | None, dict[str, PresenceState], bool]:
    """Map typed/spoken free-text reply to structured closed-ontology features with negation."""
    norm = normalize_text(reply_text)
    tokens = set(norm.split())
    extra_symptoms: dict[str, PresenceState] = {}

    kw_res = match_keywords(reply_text)
    for sid in kw_res.present_symptoms:
        extra_symptoms[sid] = PresenceState.PRESENT
    for sid in kw_res.absent_symptoms:
        extra_symptoms.setdefault(sid, PresenceState.ABSENT)

    parsed_duration = (
        _deterministic_parse_duration(reply_text)
        if question.ontology_id == "duration_hours" or question.answer_type == "duration"
        else None
    )

    state = PresenceState.UNKNOWN
    if question.ontology_id in extra_symptoms:
        state = extra_symptoms[question.ontology_id]
    elif tokens & NO_TOKENS:
        state = PresenceState.ABSENT
    elif tokens & YES_TOKENS:
        state = PresenceState.PRESENT

    llm_failed = False
    if llm_provider is not None and state == PresenceState.UNKNOWN and parsed_duration is None:
        valid_ids = {item.id for item in load_ontology().items}
        prompt = render_prompt(
            "answer_parse_v1.txt",
            ontology_compact=build_compact_ontology_text(),
            ontology_feature=question.ontology_id,
            answer_type=question.answer_type,
            question_text=question.question_en,
            user_reply=redact_pii(reply_text),
        )
        try:
            out = llm_provider.generate_json(prompt, FreeTextAnswerSchema, timeout=timeout)
            state = out.state
            if out.duration_hours is not None and parsed_duration is None:
                parsed_duration = out.duration_hours
            for pair in out.additional_symptoms:
                if pair.id in valid_ids and pair.id not in extra_symptoms:
                    extra_symptoms[pair.id] = pair.state
        except LLMError:
            llm_failed = True

    return state, parsed_duration, extra_symptoms, llm_failed
