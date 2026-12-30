"""Adaptive conversational question library loader, complaint-area detector, and I3 guard."""

from functools import lru_cache
from pathlib import Path
import re
from typing import Callable, Literal

from pydantic import BaseModel, Field, model_validator
import yaml

from app.triage.loader import load_ontology, load_rules
from app.triage.schemas import (
    LEVEL_RANK,
    ClarifyingQuestion,
    Features,
    LocalizedLabel,
    PresenceState,
    TriageLevel,
)

MAX_QUESTIONS_PER_SESSION = 3
DEFAULT_ADAPTIVE_MAX_QUESTIONS = 8
QUESTION_LIBRARY_DIR = Path(__file__).resolve().parent / "question_library"


class QuestionBankEntry(BaseModel):
    """Legacy fixed question bank entry preserved for deterministic fallback."""

    id: str
    ontology_id: str
    question_en: str
    question_ta: str
    priority: int


class AppliesWhen(BaseModel):
    """Demographic applicability condition for a library question."""

    age_group: Literal["any", "infant_under_3m", "under_5", "child", "adult", "over_60"] = "any"
    sex: Literal["any", "f", "m", "other"] = "any"
    pregnant: bool | None = None


class LibraryQuestion(BaseModel):
    """Validated question entry from question_library/*.yaml."""

    id: str = Field(min_length=1)
    complaint_area: str = ""
    text_en: str = Field(min_length=1)
    text_ta: str = Field(min_length=1)
    answer_type: Literal["yes_no", "choice", "duration", "free_text"] = "yes_no"
    ontology_feature: str = Field(min_length=1)
    informs_rules: list[str] = Field(default_factory=list)
    applies_when: AppliesWhen = Field(default_factory=AppliesWhen)
    priority: int = Field(default=50, ge=1)
    is_red_flag: bool = False
    review: Literal["needed", "verified"] = "needed"


class QuestionAreaDocument(BaseModel):
    """Schema for one complaint-area YAML file."""

    complaint_area: str = Field(min_length=1)
    questions: list[LibraryQuestion] = Field(min_length=1)

    @model_validator(mode="after")
    def _sync_area(self) -> "QuestionAreaDocument":
        for q in self.questions:
            if not q.complaint_area:
                q.complaint_area = self.complaint_area
        return self


QUESTION_BANK: tuple[QuestionBankEntry, ...] = (
    QuestionBankEntry(
        id="q_unresponsive",
        ontology_id="unresponsive",
        question_en="Is the person unconscious, unresponsive, or unable to wake up?",
        question_ta="நோயாளி சுயநினைவின்றி இருக்கிறாரா அல்லது எழுப்ப முடியவில்லையா?",
        priority=10,
    ),
    QuestionBankEntry(
        id="q_not_breathing",
        ontology_id="not_breathing",
        question_en="Has the person stopped breathing or are they only gasping?",
        question_ta="நோயாளி மூச்சு விடுவதை நிறுத்திவிட்டாரா?",
        priority=15,
    ),
    QuestionBankEntry(
        id="q_shortness_of_breath",
        ontology_id="shortness_of_breath",
        question_en="Are they having difficulty breathing or shortness of breath?",
        question_ta="மூச்சுத்திணறல் அல்லது மூச்சு விட சிரமம் உள்ளதா?",
        priority=20,
    ),
    QuestionBankEntry(
        id="q_chest_pain",
        ontology_id="chest_pain",
        question_en="Do they have chest pain, pressure, or tightness?",
        question_ta="நெஞ்சு வலி அல்லது மார்பு இறுக்கம் உள்ளதா?",
        priority=25,
    ),
    QuestionBankEntry(
        id="q_severe_bleeding",
        ontology_id="severe_bleeding",
        question_en="Is there heavy or uncontrolled bleeding?",
        question_ta="அதிக அல்லது நிற்காத இரத்தப்போக்கு உள்ளதா?",
        priority=30,
    ),
    QuestionBankEntry(
        id="q_seizure_fits",
        ontology_id="seizure_fits",
        question_en="Have they had fits, seizures, or body convulsions?",
        question_ta="வலிப்பு அல்லது உடல் இழுப்பு ஏற்பட்டதா?",
        priority=35,
    ),
    QuestionBankEntry(
        id="q_vaginal_bleeding_pregnancy",
        ontology_id="vaginal_bleeding_pregnancy",
        question_en="Is there any vaginal bleeding during pregnancy?",
        question_ta="கர்ப்ப காலத்தில் இரத்தப்போக்கு உள்ளதா?",
        priority=40,
    ),
    QuestionBankEntry(
        id="q_unable_to_drink_breastfeed",
        ontology_id="unable_to_drink_breastfeed",
        question_en="Is the child unable to drink fluids or breastfeed?",
        question_ta="குழந்தை பால் அல்லது தண்ணீர் குடிக்க முடியவில்லையா?",
        priority=45,
    ),
    QuestionBankEntry(
        id="q_high_fever",
        ontology_id="high_fever",
        question_en="Do they have a high fever?",
        question_ta="அதிக காய்ச்சல் உள்ளதா?",
        priority=50,
    ),
    QuestionBankEntry(
        id="q_persistent_vomiting",
        ontology_id="persistent_vomiting",
        question_en="Are they vomiting repeatedly or unable to keep fluids down?",
        question_ta="தொடர்ந்து வாந்தி எடுக்கிறார்களா?",
        priority=55,
    ),
    QuestionBankEntry(
        id="q_severe_abdominal_pain",
        ontology_id="severe_abdominal_pain",
        question_en="Do they have severe abdominal or stomach pain?",
        question_ta="கடுமையான வயிற்று வலி உள்ளதா?",
        priority=60,
    ),
)

COMPLAINT_AREA_CUES: dict[str, tuple[str, ...]] = {
    "chest": (
        "chest", "heart", "palpitation", "angina", "nenju", "maarbu", "marbu",
        "நெஞ்சு", "மார்பு", "இதயம்", "வியர்வை", "sweat",
    ),
    "breathing": (
        "breath", "breathing", "wheez", "asthma", "chok", "cough", "stridor", "moochu",
        "மூச்சு", "இருமல்", "ஆஸ்துமா", "திணறல்",
    ),
    "abdomen": (
        "stomach", "abdomen", "abdominal", "belly", "vomit", "diarrhea", "diarrhoea",
        "loose motion", "jaundice", "stool", "vayiru", "vayitru", "vanthi",
        "வயிறு", "வயிற்று", "வாந்தி", "மலம்", "காமாலை",
    ),
    "head_and_nerves": (
        "headache", "migraine", "seizure", "fits", "unconscious", "faint", "dizzy",
        "stroke", "droop", "slurred", "weakness", "numb", "confused", "neck stiff",
        "valippu", "thalai", "mayakkam", "தலை", "வலிப்பு", "மயக்கம்", "கழுத்து",
    ),
    "fever_and_infection": (
        "fever", "chills", "cold", "infection", "sore throat", "body ache", "kaichal",
        "kachal", "sali", "காய்ச்சல்", "சளி", "உடல் வலி",
    ),
    "injury_and_bleeding": (
        "bleed", "bleeding", "blood", "cut", "wound", "fracture", "broken", "accident",
        "fall", "burn", "snake", "poison", "overdose", "bite", "scorpion", "trauma",
        "ratham", "rathapokku", "paambu", "kadi", "இரத்த", "வெட்டு", "விபத்து", "தீக்காயம்", "பாம்பு",
    ),
    "pregnancy": (
        "pregnant", "pregnancy", "labour", "labor", "delivery", "baby movement", "fetal",
        "postpartum", "water broke", "karppam", "karpam", "prasavam", "கர்ப்ப", "பிரசவ",
    ),
    "child_under_5": (
        "child", "baby", "infant", "toddler", "newborn", "breastfeed", "kuzhanthai",
        "papa", "குழந்தை", "பச்சிளம்",
    ),
    "skin": (
        "skin", "rash", "hives", "itch", "swelling", "allergy", "blister", "thol",
        "arippu", "தோல்", "தடிப்பு", "அரிப்பு", "வீக்கம்",
    ),
    "urinary": (
        "urine", "urinary", "urinate", "pee", "bladder", "passing urine", "siruneer",
        "சிறுநீர்",
    ),
    "eye": (
        "eye", "vision", "blind", "blur", "kan", "paarvai", "கண்", "பார்வை",
    ),
    "ear_nose_throat": (
        "ear", "throat", "nose", "tonsils", "swallow", "kaadhu", "thondai", "mookku",
        "காது", "தொண்டை", "மூக்கு",
    ),
    "diabetes_and_bp": (
        "sugar", "diabetes", "insulin", "glucose", "bp", "blood pressure", "hypertension",
        "sugar low", "sarkkarai", "raththa azhutham", "சர்க்கரை", "இரத்த அழுத்தம்",
    ),
}

BODY_SYSTEM_TO_AREAS: dict[str, list[str]] = {
    "cardiovascular": ["chest", "diabetes_and_bp"],
    "respiratory": ["breathing"],
    "gastrointestinal": ["abdomen"],
    "neurological": ["head_and_nerves"],
    "infectious_general": ["fever_and_infection"],
    "trauma_bleeding": ["injury_and_bleeding"],
    "toxicology": ["injury_and_bleeding", "skin"],
    "obstetric": ["pregnancy"],
    "pediatric": ["child_under_5"],
    "urinary": ["urinary"],
}


@lru_cache
def load_question_library(library_dir: Path = QUESTION_LIBRARY_DIR) -> tuple[LibraryQuestion, ...]:
    """Load and validate all complaint-area question YAML files."""
    if not library_dir.exists():
        return ()

    ontology_ids = {item.id for item in load_ontology().items}
    valid_features = ontology_ids | {"duration_hours", "severity"}
    valid_rules = {r.id for r in load_rules()}

    questions: list[LibraryQuestion] = []
    seen_ids: set[str] = set()

    for yaml_path in sorted(library_dir.glob("*.yaml")):
        raw = yaml.safe_load(yaml_path.read_text(encoding="utf-8"))
        doc = QuestionAreaDocument.model_validate(raw)
        for q in doc.questions:
            if q.id in seen_ids:
                raise ValueError(f"Duplicate question id '{q.id}' in {yaml_path}")
            if q.ontology_feature not in valid_features:
                raise ValueError(
                    f"Question '{q.id}' references unknown ontology_feature '{q.ontology_feature}'"
                )
            unknown_rules = [rid for rid in q.informs_rules if rid not in valid_rules]
            if unknown_rules:
                raise ValueError(
                    f"Question '{q.id}' references unknown rules {unknown_rules}"
                )
            seen_ids.add(q.id)
            questions.append(q)

    return tuple(questions)


def _cue_matches(cue: str, text_low: str) -> bool:
    """Match ASCII cues on word boundaries so 'ear' does not match 'heart' or 'nearest'."""
    if cue.isascii():
        if len(cue) <= 3:
            return bool(re.search(rf"\b{re.escape(cue)}\b", text_low))
        return bool(re.search(rf"\b{re.escape(cue)}", text_low))
    return cue in text_low


def detect_complaint_areas(raw_text: str, features: Features) -> list[str]:
    """Identify complaint areas mentioned in text or present in extracted features."""
    low = raw_text.lower()
    scores: dict[str, int] = {}

    for area, cues in COMPLAINT_AREA_CUES.items():
        hits = sum(1 for cue in cues if _cue_matches(cue, low))
        if hits > 0:
            scores[area] = hits

    ontology_by_id = {item.id: item for item in load_ontology().items}
    for sid, state in features.symptoms.items():
        if state != PresenceState.PRESENT:
            continue
        item = ontology_by_id.get(sid)
        if item is None:
            continue
        for area in BODY_SYSTEM_TO_AREAS.get(item.body_system, []):
            scores[area] = scores.get(area, 0) + 2

    if features.pregnant is True and "pregnancy" not in scores:
        if any(k in low for k in ("bleed", "pain", "swelling", "baby", "வலி", "இரத்த")):
            scores["pregnancy"] = 1
    if features.age_years is not None and features.age_years < 5.0 and "child_under_5" not in scores:
        if scores:
            scores["child_under_5"] = 1

    ranked = sorted(scores.items(), key=lambda kv: (-kv[1], kv[0]))
    return [area for area, _ in ranked]


def _is_entry_applicable(entry: QuestionBankEntry, features: Features) -> bool:
    if entry.ontology_id == "vaginal_bleeding_pregnancy":
        return features.pregnant is True
    if entry.ontology_id == "unable_to_drink_breastfeed":
        return features.age_years is not None and features.age_years < 5.0
    return True


def _matches_age_group(age_years: float | None, age_group: str) -> bool:
    if age_group == "any":
        return True
    if age_years is None:
        return False
    if age_group == "infant_under_3m":
        return age_years < 0.25
    if age_group == "under_5":
        return age_years < 5.0
    if age_group == "child":
        return age_years < 18.0
    if age_group == "adult":
        return 18.0 <= age_years < 60.0
    if age_group == "over_60":
        return age_years >= 60.0
    return False


def _is_library_q_applicable(q: LibraryQuestion, features: Features) -> bool:
    aw = q.applies_when
    if not _matches_age_group(features.age_years, aw.age_group):
        return False
    if aw.sex != "any" and features.sex != aw.sex:
        return False
    if aw.pregnant is not None and features.pregnant is not aw.pregnant:
        return False
    return True


def _feature_is_unknown(q: LibraryQuestion, features: Features) -> bool:
    if q.ontology_feature == "duration_hours":
        return features.duration_hours is None
    if q.ontology_feature == "severity":
        return features.severity == "unknown"
    return features.get_state(q.ontology_feature) == PresenceState.UNKNOWN


def _probe_potential_level(
    q: LibraryQuestion,
    features: Features,
    level_probe: Callable[[Features], TriageLevel],
) -> TriageLevel:
    if q.ontology_feature == "duration_hours":
        hypothetical = features.model_copy(update={"duration_hours": 72.0})
        return level_probe(hypothetical)
    if q.ontology_feature == "severity":
        hypothetical = features.model_copy(update={"severity": "severe"})
        return level_probe(hypothetical)
    hypothetical_symptoms = dict(features.symptoms)
    hypothetical_symptoms[q.ontology_feature] = PresenceState.PRESENT
    hypothetical = features.model_copy(update={"symptoms": hypothetical_symptoms})
    return level_probe(hypothetical)


def _lexical_relevance(q: LibraryQuestion, raw_text: str) -> int:
    tokens = {tok for tok in re.findall(r"[a-zA-Z\u0B80-\u0BFF]+", raw_text.lower()) if len(tok) >= 3}
    if not tokens:
        return 0
    haystack = f"{q.text_en} {q.text_ta} {q.ontology_feature.replace('_', ' ')}".lower()
    return sum(1 for tok in tokens if tok in haystack)


def select_next_questions(
    features: Features,
    *,
    current_level: TriageLevel,
    asked_question_ids: list[str],
    level_probe: Callable[[Features], TriageLevel],
    max_questions: int = MAX_QUESTIONS_PER_SESSION,
) -> list[ClarifyingQuestion]:
    """Deterministically pick up to max_questions missing fields that raise level most."""
    remaining_budget = max(0, max_questions - len(asked_question_ids))
    if remaining_budget == 0 or current_level == TriageLevel.RED:
        return []

    asked_set = set(asked_question_ids)
    current_rank = LEVEL_RANK[current_level]
    scored: list[tuple[int, int, ClarifyingQuestion]] = []

    for entry in QUESTION_BANK:
        if entry.id in asked_set:
            continue
        if not _is_entry_applicable(entry, features):
            continue
        if features.get_state(entry.ontology_id) != PresenceState.UNKNOWN:
            continue

        hypothetical_symptoms = dict(features.symptoms)
        hypothetical_symptoms[entry.ontology_id] = PresenceState.PRESENT
        hypothetical_features = features.model_copy(update={"symptoms": hypothetical_symptoms})
        potential_level = level_probe(hypothetical_features)
        gain = LEVEL_RANK[potential_level] - current_rank
        if gain <= 0:
            continue

        scored.append(
            (
                -gain,
                entry.priority,
                ClarifyingQuestion(
                    id=entry.id,
                    ontology_id=entry.ontology_id,
                    question_en=entry.question_en,
                    question_ta=LocalizedLabel(text=entry.question_ta, review="needed"),
                    max_potential_level=potential_level,
                    complaint_area="general",
                    answer_type="yes_no",
                    informs_rules=[],
                    is_red_flag=potential_level == TriageLevel.RED,
                ),
            )
        )

    scored.sort(key=lambda item: (item[0], item[1], item[2].id))
    return [item[2] for item in scored[:remaining_budget]]


def select_adaptive_questions(
    features: Features,
    *,
    raw_text: str,
    current_level: TriageLevel,
    asked_question_ids: list[str],
    level_probe: Callable[[Features], TriageLevel],
    max_questions: int = DEFAULT_ADAPTIVE_MAX_QUESTIONS,
) -> tuple[list[ClarifyingQuestion], list[str]]:
    """Rank conversational candidates within detected complaint areas.

    Order: (a) level-changing power, (b) red-flag priority, (c) user-text relevance.
    Falls back cleanly to legacy QUESTION_BANK if no area matches.
    """
    remaining_budget = max(0, max_questions - len(asked_question_ids))
    areas = detect_complaint_areas(raw_text, features)
    if remaining_budget == 0 or current_level == TriageLevel.RED:
        return [], areas

    library = load_question_library()
    if not library:
        return (
            select_next_questions(
                features,
                current_level=current_level,
                asked_question_ids=asked_question_ids,
                level_probe=level_probe,
                max_questions=max_questions,
            ),
            areas,
        )

    asked_set = set(asked_question_ids)
    area_rank = {area: idx for idx, area in enumerate(areas)}
    pool = [q for q in library if q.complaint_area in area_rank] if areas else list(library)
    if not pool:
        pool = list(library)

    current_rank = LEVEL_RANK[current_level]
    scored: list[tuple[int, int, int, int, int, ClarifyingQuestion]] = []
    seen_features: set[str] = set()

    for q in pool:
        if q.id in asked_set:
            continue
        if q.ontology_feature in seen_features:
            continue
        if not _is_library_q_applicable(q, features):
            continue
        if not _feature_is_unknown(q, features):
            continue

        potential_level = _probe_potential_level(q, features, level_probe)
        gain = LEVEL_RANK[potential_level] - current_rank
        if areas:
            # Stay inside the detected complaint area(s): keep questions that
            # can raise the level, are red-flag checks in this area, or inform
            # an open rule while already at AMBER.
            if gain <= 0 and not q.is_red_flag and not (current_level == TriageLevel.AMBER and q.informs_rules):
                continue
        elif gain <= 0:
            continue

        seen_features.add(q.ontology_feature)
        rel = _lexical_relevance(q, raw_text)
        a_idx = area_rank.get(q.complaint_area, 99)
        scored.append(
            (
                -gain,
                0 if q.is_red_flag else 1,
                q.priority,
                -rel,
                a_idx,
                ClarifyingQuestion(
                    id=q.id,
                    ontology_id=q.ontology_feature,
                    question_en=q.text_en,
                    question_ta=LocalizedLabel(text=q.text_ta, review=q.review),
                    max_potential_level=potential_level,
                    complaint_area=q.complaint_area,
                    answer_type=q.answer_type,
                    informs_rules=list(q.informs_rules),
                    is_red_flag=q.is_red_flag,
                ),
            )
        )

    scored.sort(key=lambda item: (item[0], item[1], item[2], item[3], item[4], item[5].id))
    selected = [item[5] for item in scored[:remaining_budget]]

    if not selected and not areas:
        selected = select_next_questions(
            features,
            current_level=current_level,
            asked_question_ids=asked_question_ids,
            level_probe=level_probe,
            max_questions=max_questions,
        )
    return selected, areas


def enforce_green_invariant(
    *,
    base_level: TriageLevel,
    extraction_complete: bool,
    open_questions: list[ClarifyingQuestion],
) -> TriageLevel:
    """Enforce Invariant I3: GREEN only when complete, no RED/AMBER fired, no open question."""
    if base_level != TriageLevel.GREEN:
        return base_level
    if not extraction_complete or len(open_questions) > 0:
        return TriageLevel.AMBER
    return TriageLevel.GREEN
