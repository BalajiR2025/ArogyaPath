"""Tests for safety invariants I1/I3, deterministic questions, and Hypothesis monotonicity."""

from hypothesis import given, settings as hyp_settings
from hypothesis import strategies as st

from app.triage.engine import evaluate_case
from app.triage.loader import load_ontology
from app.triage.questions import QUESTION_BANK
from app.triage.schemas import LEVEL_RANK, Features, PresenceState, TriageLevel

ONTOLOGY_IDS = [item.id for item in load_ontology().items]


def test_green_impossible_when_incomplete_or_questions_open() -> None:
    # Mild symptom only, other red-flag symptoms unknown -> open questions -> AMBER (never GREEN)
    incomplete_or_open = Features(
        age_years=25,
        sex="m",
        severity="mild",
        symptoms={"mild_cough_cold": PresenceState.PRESENT},
        extraction_complete=True,
    )
    res_open = evaluate_case(incomplete_or_open)
    assert len(res_open.open_questions) == 3
    assert res_open.level == TriageLevel.AMBER

    # Even if all questions are answered absent, incomplete extraction blocks GREEN
    all_answered = {entry.ontology_id: PresenceState.ABSENT for entry in QUESTION_BANK}
    all_answered["mild_cough_cold"] = PresenceState.PRESENT
    incomplete_features = Features(
        age_years=25,
        sex="m",
        severity="mild",
        symptoms=all_answered,
        extraction_complete=False,
    )
    res_incomplete = evaluate_case(incomplete_features)
    assert res_incomplete.open_questions == []
    assert res_incomplete.level == TriageLevel.AMBER

    # GREEN only when extraction_complete=True, no RED/AMBER fired, and no open questions
    complete_features = incomplete_features.model_copy(update={"extraction_complete": True})
    res_green = evaluate_case(complete_features)
    assert res_green.open_questions == []
    assert res_green.level == TriageLevel.GREEN


def test_question_selection_deterministic_max_3_and_prioritizes_red_impact() -> None:
    features = Features(
        age_years=30,
        sex="m",
        symptoms={"high_fever": PresenceState.PRESENT},
        extraction_complete=True,
    )
    r1 = evaluate_case(features)
    r2 = evaluate_case(features)

    assert len(r1.open_questions) == 3
    assert [q.id for q in r1.open_questions] == [q.id for q in r2.open_questions]
    assert all(q.max_potential_level == TriageLevel.RED for q in r1.open_questions)

    # Respects max 3 per session when 2 questions were already asked
    r_partial = evaluate_case(features, asked_question_ids=["q_unresponsive", "q_not_breathing"])
    assert len(r_partial.open_questions) == 1

    # No questions asked once already RED
    red_features = Features(
        age_years=30,
        sex="m",
        symptoms={"chest_pain": PresenceState.PRESENT},
        extraction_complete=True,
    )
    r_red = evaluate_case(red_features)
    assert r_red.level == TriageLevel.RED
    assert r_red.open_questions == []


@hyp_settings(max_examples=75)
@given(
    age=st.one_of(st.none(), st.floats(min_value=0.1, max_value=95.0, allow_nan=False)),
    sex=st.sampled_from(["f", "m", "other", "unknown"]),
    pregnant=st.one_of(st.none(), st.booleans()),
    extraction_complete=st.booleans(),
    initial_symptoms=st.dictionaries(
        keys=st.sampled_from(ONTOLOGY_IDS),
        values=st.sampled_from([PresenceState.PRESENT, PresenceState.ABSENT, PresenceState.UNKNOWN]),
        max_size=6,
    ),
    added_symptom=st.sampled_from(ONTOLOGY_IDS),
)
def test_adding_present_symptom_never_lowers_triage_level(
    age: float | None,
    sex: str,
    pregnant: bool | None,
    extraction_complete: bool,
    initial_symptoms: dict[str, PresenceState],
    added_symptom: str,
) -> None:
    before_features = Features(
        age_years=age,
        sex=sex,  # type: ignore[arg-type]
        pregnant=pregnant if sex == "f" else None,
        symptoms=initial_symptoms,
        extraction_complete=extraction_complete,
    )
    after_symptoms = dict(initial_symptoms)
    after_symptoms[added_symptom] = PresenceState.PRESENT
    after_features = before_features.model_copy(update={"symptoms": after_symptoms})

    before_eval = evaluate_case(before_features)
    after_eval = evaluate_case(after_features)
    assert LEVEL_RANK[after_eval.level] >= LEVEL_RANK[before_eval.level]
