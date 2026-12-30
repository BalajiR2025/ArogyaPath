"""Doctor-reviewable YAML advice templates and structured final-answer builder."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
import re
from typing import Any, Literal

from pydantic import BaseModel, Field
import yaml

from app.llm.base import LLMError, LLMProvider
from app.triage.schemas import Features, PresenceState, TriageLevel

ADVICE_TEMPLATES_DIR = Path(__file__).resolve().parent / "advice_templates"

_UNSAFE_ADVICE_RE = re.compile(
    r"\b(\d+\s*(mg|ml|mcg|g|tablets?|capsules?|drops?)|dose|dosage|prescribe|diagnosis|you have\b)\b",
    re.IGNORECASE,
)

_AREA_LABELS_EN: dict[str, str] = {
    "chest": "chest symptoms",
    "breathing": "breathing or cough symptoms",
    "abdomen": "stomach or abdominal symptoms",
    "head_and_nerves": "headache or neurological symptoms",
    "fever_and_infection": "fever or infection symptoms",
    "injury_and_bleeding": "injury, burn, or bleeding",
    "pregnancy": "pregnancy-related symptoms",
    "child_under_5": "young child symptoms",
    "skin": "skin or rash symptoms",
    "urinary": "urinary symptoms",
    "eye": "eye symptoms",
    "ear_nose_throat": "ear, nose, or throat symptoms",
    "diabetes_and_bp": "blood sugar or blood pressure symptoms",
    "general": "general symptoms",
}

_AREA_LABELS_TA: dict[str, str] = {
    "chest": "நெஞ்சு தொடர்பான அறிகுறிகள்",
    "breathing": "மூச்சு அல்லது இருமல் அறிகுறிகள்",
    "abdomen": "வயிறு தொடர்பான அறிகுறிகள்",
    "head_and_nerves": "தலைவலி அல்லது நரம்பியல் அறிகுறிகள்",
    "fever_and_infection": "காய்ச்சல் அல்லது தொற்று அறிகுறிகள்",
    "injury_and_bleeding": "காயம், தீக்காயம் அல்லது இரத்தப்போக்கு",
    "pregnancy": "கர்ப்ப கால அறிகுறிகள்",
    "child_under_5": "குழந்தை நல அறிகுறிகள்",
    "skin": "தோல் அறிகுறிகள்",
    "urinary": "சிறுநீர் தொடர்பான அறிகுறிகள்",
    "eye": "கண் அறிகுறிகள்",
    "ear_nose_throat": "காது, மூக்கு அல்லது தொண்டை அறிகுறிகள்",
    "diabetes_and_bp": "சர்க்கரை அல்லது இரத்த அழுத்த அறிகுறிகள்",
    "general": "பொது அறிகுறிகள்",
}


class StructuredAdvice(BaseModel):
    """Structured final triage answer built from reviewable YAML templates."""

    complaint_area: str = "general"
    review: Literal["needed", "approved"] = "needed"
    what_i_understood: str
    level_and_why: str
    what_to_do_now: str
    warning_signs: str
    when_to_go_to_hospital: str
    facility_type: str
    home_care: str | None = None


class _RephrasedAdvicePayload(BaseModel):
    """Strict schema for optional LLM rephrasing of advice templates."""

    what_i_understood: str = Field(min_length=5, max_length=600)
    level_and_why: str = Field(min_length=5, max_length=600)
    what_to_do_now: str = Field(min_length=5, max_length=600)
    warning_signs: str = Field(min_length=5, max_length=600)
    when_to_go_to_hospital: str = Field(min_length=5, max_length=600)
    facility_type: str = Field(min_length=3, max_length=300)
    home_care: str | None = Field(default=None, max_length=600)


@lru_cache
def load_advice_templates() -> dict[str, dict[str, Any]]:
    """Load and cache all complaint-area advice templates from advice_templates/*.yaml."""
    templates: dict[str, dict[str, Any]] = {}
    if not ADVICE_TEMPLATES_DIR.exists():
        return templates
    for path in sorted(ADVICE_TEMPLATES_DIR.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(raw, dict) and raw.get("complaint_area"):
            templates[str(raw["complaint_area"])] = raw
    return templates


def _format_understood_summary(
    *,
    features: Features,
    primary_area: str,
    language: str,
) -> str:
    present = [
        k.replace("_", " ")
        for k, v in features.symptoms.items()
        if v == PresenceState.PRESENT
    ]
    absent = [
        k.replace("_", " ")
        for k, v in features.symptoms.items()
        if v == PresenceState.ABSENT
    ]
    is_ta = language == "ta"
    area_label = (_AREA_LABELS_TA if is_ta else _AREA_LABELS_EN).get(primary_area, primary_area)
    parts: list[str] = []
    if is_ta:
        parts.append(f"பிரிவு: {area_label}.")
        if present:
            parts.append(f"கண்டறியப்பட்ட அறிகுறிகள்: {', '.join(present[:6])}.")
        if absent:
            parts.append(f"இல்லை எனப் பதிலளித்தவை: {', '.join(absent[:6])}.")
        if features.duration_hours is not None:
            parts.append(f"கால அளவு: {int(features.duration_hours)} மணி நேரம்.")
    else:
        parts.append(f"Area: {area_label}.")
        if present:
            parts.append(f"Reported present: {', '.join(present[:6])}.")
        if absent:
            parts.append(f"Reported absent: {', '.join(absent[:6])}.")
        if features.duration_hours is not None:
            parts.append(f"Duration: {int(features.duration_hours)} hours.")
    return " ".join(parts)


def _contains_unsafe_medical_addition(text: str | None) -> bool:
    return bool(text and _UNSAFE_ADVICE_RE.search(text))


def build_structured_advice(
    *,
    level: TriageLevel,
    detected_areas: list[str],
    features: Features,
    reasons: list[str],
    language: str,
    llm_provider: LLMProvider | None = None,
    llm_failed: bool = False,
    timeout: float = 5.0,
) -> StructuredAdvice:
    """Build structured advice from YAML templates, with optional safe LLM rephrasing."""
    templates = load_advice_templates()
    primary_area = next((a for a in detected_areas if a in templates), "general")
    area_doc = templates.get(primary_area) or templates.get("general") or {}
    levels_map = area_doc.get("levels") or {}
    lvl_block = levels_map.get(level.value) or {}
    review = "approved" if area_doc.get("review") == "approved" else "needed"

    suffix = "ta" if language == "ta" else "en"
    what_i_understood = _format_understood_summary(
        features=features,
        primary_area=primary_area,
        language=language,
    )
    base_why = str(lvl_block.get(f"level_and_why_{suffix}") or "").strip()
    if reasons and not any("No red or amber" in r or "அபாய அறிகுறிகள் எதுவும்" in r for r in reasons):
        reason_note = " ".join(reasons[:2]).strip()
        level_and_why = f"{base_why} ({reason_note})" if base_why else reason_note
    else:
        level_and_why = base_why or (reasons[0] if reasons else level.value)

    advice = StructuredAdvice(
        complaint_area=primary_area,
        review="approved" if review == "approved" else "needed",
        what_i_understood=what_i_understood,
        level_and_why=level_and_why,
        what_to_do_now=str(lvl_block.get(f"what_to_do_now_{suffix}") or "").strip(),
        warning_signs=str(lvl_block.get(f"warning_signs_{suffix}") or "").strip(),
        when_to_go_to_hospital=str(lvl_block.get(f"when_to_go_to_hospital_{suffix}") or "").strip(),
        facility_type=str(lvl_block.get(f"facility_type_{suffix}") or "").strip(),
        home_care=(
            str(lvl_block.get(f"home_care_{suffix}") or "").strip() or None
            if level == TriageLevel.GREEN
            else None
        ),
    )

    if llm_provider is not None and not llm_failed:
        target_lang = "Tamil" if language == "ta" else ("Tanglish (Tamil in English letters)" if language == "tg" else "English")
        prompt = (
            "Rephrase the following structured triage guidance into warm, plain "
            f"{target_lang}. Preserve the exact meaning of every field. "
            "Do NOT add any medical claims, diagnoses, disease names, or medicine doses (mg/ml/tablets). "
            "Return JSON matching the exact keys.\n"
            f"Input JSON: {advice.model_dump_json()}"
        )
        try:
            rephrased = llm_provider.generate_json(
                prompt,
                schema=_RephrasedAdvicePayload,
                timeout=timeout,
            )
            fields_to_check = [
                rephrased.what_i_understood,
                rephrased.level_and_why,
                rephrased.what_to_do_now,
                rephrased.warning_signs,
                rephrased.when_to_go_to_hospital,
                rephrased.facility_type,
                rephrased.home_care,
            ]
            if not any(_contains_unsafe_medical_addition(f) for f in fields_to_check):
                advice = StructuredAdvice(
                    complaint_area=advice.complaint_area,
                    review=advice.review,
                    what_i_understood=rephrased.what_i_understood,
                    level_and_why=rephrased.level_and_why,
                    what_to_do_now=rephrased.what_to_do_now,
                    warning_signs=rephrased.warning_signs,
                    when_to_go_to_hospital=rephrased.when_to_go_to_hospital,
                    facility_type=rephrased.facility_type,
                    home_care=rephrased.home_care if level == TriageLevel.GREEN else None,
                )
        except (LLMError, ValueError, Exception):
            # I2: fall back deterministically to the reviewed YAML template text.
            pass

    return advice
