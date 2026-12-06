"""Tests for Tanglish normalisation, extraction mapping, escalation, and Hypothesis I1."""

from hypothesis import given, settings as hyp_settings
from hypothesis import strategies as st

from app.llm.base import LLMInvalidJSONError, LLMTimeoutError
from app.llm.escalate import run_escalate_only_check
from app.llm.extraction import extract_symptoms
from app.llm.fake import FakeProvider, FakeStep
from app.triage.engine import evaluate_rules
from app.triage.loader import load_ontology
from app.triage.normalise import normalise_input
from app.triage.schemas import LEVEL_RANK, Features, PresenceState, TriageLevel
from app.triage.service import TriageService

ONTOLOGY_IDS = [item.id for item in load_ontology().items]


def test_tanglish_lexicon_avoids_llm_when_known_and_uses_llm_for_unknown() -> None:
    fake = FakeProvider(
        [{"normalised_text": "abdominal cramps", "token_mappings": {"vaitrukuruppu": "cramps"}}]
    )
    known = normalise_input("nenju vali kooda vervai", llm_provider=fake)
    assert known.used_llm_fallback is False
    assert fake.call_count == 0
    assert "chest pain" in known.normalised_text

    unknown = normalise_input("patient has vaitrukuruppu since morning", llm_provider=fake)
    assert unknown.used_llm_fallback is True
    assert "vaitrukuruppu" in unknown.unknown_tokens
    assert fake.call_count == 1
    assert unknown.normalised_text == "abdominal cramps"


def test_extraction_moves_hallucinated_ontology_ids_to_unmapped() -> None:
    fake = FakeProvider(
        [
            {
                "symptoms": [
                    {"id": "high_fever", "state": "present"},
                    {"id": "invented_syndrome_xyz", "state": "present"},
                ],
                "duration_hours": 24,
                "severity": "moderate",
                "unmapped": ["feeling chilly"],
            }
        ]
    )
    res = extract_symptoms("high fever and feeling chilly", llm_provider=fake)
    assert res.symptoms == {"high_fever": PresenceState.PRESENT}
    assert "invented_syndrome_xyz" in res.unmapped
    assert "feeling chilly" in res.unmapped


def test_escalate_only_check_cannot_return_level_and_only_escalates() -> None:
    # Even if a malicious/buggy LLM tries to inject "level": "GREEN", schema ignores it.
    fake = FakeProvider(
        [
            {
                "level": "GREEN",
                "missed_danger_signs": [
                    {"ontology_id": "seizure_fits", "confidence": 0.9, "rationale": "jerking"},
                    {"ontology_id": "hallucinated_id", "confidence": 0.95, "rationale": "bad"},
                ],
            }
        ]
    )
    features = Features(
        age_years=30,
        sex="m",
        symptoms={"high_fever": PresenceState.PRESENT},
    )
    esc = run_escalate_only_check(
        "patient had jerking movements with fever",
        features=features,
        current_level=TriageLevel.AMBER,
        current_rule_hits=[],
        llm_provider=fake,
    )
    assert esc.escalation_level == TriageLevel.RED
    assert "hallucinated_id" in esc.ignored_ids
    assert [s.ontology_id for s in esc.accepted_danger_signs] == ["seizure_fits"]


@hyp_settings(max_examples=40)
@given(
    symptom_map=st.dictionaries(
        keys=st.sampled_from(ONTOLOGY_IDS),
        values=st.sampled_from([PresenceState.PRESENT, PresenceState.ABSENT, PresenceState.UNKNOWN]),
        max_size=5,
    ),
    failure_mode=st.sampled_from(["ok_empty", "ok_hallucinated", "timeout", "invalid_json"]),
)
def test_final_level_never_below_rules_only_level(
    symptom_map: dict[str, PresenceState],
    failure_mode: str,
) -> None:
    features = Features(
        age_years=35,
        sex="f",
        symptoms=symptom_map,
        extraction_complete=True,
    )
    rules_only_level, _, _ = evaluate_rules(features)

    if failure_mode == "ok_empty":
        provider = FakeProvider(
            default_factory=lambda _p, schema: (
                {"symptoms": [], "duration_hours": None, "severity": "unknown", "unmapped": []}
                if "symptoms" in schema.model_fields
                else {"missed_danger_signs": []}
            )
        )
    elif failure_mode == "ok_hallucinated":
        provider = FakeProvider(
            default_factory=lambda _p, schema: (
                {
                    "symptoms": [{"id": "fake_symptom", "state": "present"}],
                    "duration_hours": None,
                    "severity": "unknown",
                    "unmapped": [],
                }
                if "symptoms" in schema.model_fields
                else {"missed_danger_signs": [{"ontology_id": "fake_sign", "confidence": 0.9}]}
            )
        )
    elif failure_mode == "timeout":
        provider = FakeProvider(
            [FakeStep(error=LLMTimeoutError("timeout")), FakeStep(error=LLMTimeoutError("timeout"))]
        )
    else:
        provider = FakeProvider(
            [
                FakeStep(error=LLMInvalidJSONError("bad")),
                FakeStep(error=LLMInvalidJSONError("bad")),
            ]
        )

    service = TriageService(llm_provider=provider)
    outcome = service._run_pipeline(
        raw_text="general checkup",
        language="en",
        base_features=features,
        asked_question_ids=[],
    )
    assert LEVEL_RANK[outcome["final_level"]] >= LEVEL_RANK[rules_only_level]
