"""Fixed clarifying question bank and deterministic selection (max 3, Invariant I3)."""

from collections.abc import Callable

from app.triage.schemas import (
    LEVEL_RANK,
    ClarifyingQuestion,
    Features,
    LocalizedLabel,
    PresenceState,
    TriageLevel,
)

MAX_QUESTIONS_PER_SESSION = 3


class QuestionBankEntry:
    """Fixed yes/no question template tied to a closed ontology symptom."""

    def __init__(
        self,
        *,
        id: str,
        ontology_id: str,
        question_en: str,
        question_ta: str,
        priority: int,
    ) -> None:
        self.id = id
        self.ontology_id = ontology_id
        self.question_en = question_en
        self.question_ta = question_ta
        self.priority = priority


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


def _is_entry_applicable(entry: QuestionBankEntry, features: Features) -> bool:
    """Filter questions that only make sense for specific age/pregnancy contexts."""
    if entry.ontology_id == "vaginal_bleeding_pregnancy":
        return features.pregnant is True
    if entry.ontology_id == "unable_to_drink_breastfeed":
        return features.age_years is not None and features.age_years < 5.0
    return True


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
                ),
            )
        )

    scored.sort(key=lambda item: (item[0], item[1], item[2].id))
    return [item[2] for item in scored[:remaining_budget]]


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
