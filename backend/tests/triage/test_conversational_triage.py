"""Tests for conversational adaptive triage: 60+ library, 30 complaints, LLM bounds, undo, routing."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.llm.conversation import parse_free_text_answer, select_or_rephrase_question
from app.llm.fake import FakeProvider, FakeStep
from app.triage.engine import evaluate_rules
from app.triage.intent_router import classify_first_message
from app.triage.loader import load_rules
from app.triage.questions import (
    load_question_library,
    select_adaptive_questions,
)
from app.triage.schemas import Features, PresenceState, TriageLevel, max_level

THIRTY_SAMPLE_COMPLAINTS: list[tuple[str, str, Features]] = [
    ("chest tightness after walking", "chest", Features(age_years=50, sex="m")),
    ("heart beating very fast palpitations", "chest", Features(age_years=42, sex="f")),
    ("mild chest discomfort since morning", "chest", Features(age_years=48, sex="m")),
    ("difficulty breathing and wheezing", "breathing", Features(age_years=35, sex="m")),
    ("cough with breathing trouble", "breathing", Features(age_years=28, sex="f")),
    ("wheezing sound since last night", "breathing", Features(age_years=22, sex="m")),
    ("stomach ache and loose motion", "abdomen", Features(age_years=30, sex="m")),
    ("abdominal pain with vomiting", "abdomen", Features(age_years=27, sex="f")),
    ("yellow eyes and belly discomfort", "abdomen", Features(age_years=40, sex="m")),
    ("severe headache since yesterday", "head_and_nerves", Features(age_years=33, sex="f")),
    ("feeling dizzy and confused", "head_and_nerves", Features(age_years=65, sex="m")),
    ("stiff neck and headache", "head_and_nerves", Features(age_years=25, sex="m")),
    ("fever and chills since two days", "fever_and_infection", Features(age_years=30, sex="m")),
    ("kaichal and mild body ache", "fever_and_infection", Features(age_years=26, sex="f")),
    ("காய்ச்சல் மற்றும் சளி", "fever_and_infection", Features(age_years=29, sex="m")),
    ("fell down with deep cut on leg", "injury_and_bleeding", Features(age_years=35, sex="m")),
    ("road accident arm injury", "injury_and_bleeding", Features(age_years=24, sex="m")),
    ("burn on hand from hot oil", "injury_and_bleeding", Features(age_years=31, sex="f")),
    ("pregnant with pelvic pain", "pregnancy", Features(age_years=25, sex="f", pregnant=True)),
    ("baby movement feels low in pregnancy", "pregnancy", Features(age_years=28, sex="f", pregnant=True)),
    ("swelling and headache in pregnancy", "pregnancy", Features(age_years=27, sex="f", pregnant=True)),
    ("child age 3 crying and feverish", "child_under_5", Features(age_years=3, sex="m")),
    ("baby not drinking milk well", "child_under_5", Features(age_years=1, sex="f")),
    ("child vomiting fluids", "child_under_5", Features(age_years=2, sex="m")),
    ("skin rash and itching on arms", "skin", Features(age_years=29, sex="f")),
    ("hives and lip swelling on skin", "skin", Features(age_years=34, sex="m")),
    ("trouble passing urine since morning", "urinary", Features(age_years=55, sex="m")),
    ("eye pain after dust and light sensitivity", "eye", Features(age_years=30, sex="f")),
    ("ear pain and sore throat in child", "ear_nose_throat", Features(age_years=8, sex="m")),
    ("diabetes sugar low feeling shaky and dizzy", "diabetes_and_bp", Features(age_years=58, sex="m")),
]


def test_question_library_has_at_least_60_questions_and_red_flags_first() -> None:
    lib = load_question_library()
    assert len(lib) >= 60

    areas = {q.complaint_area for q in lib}
    assert len(areas) == 13
    for area in areas:
        area_qs = [q for q in lib if q.complaint_area == area]
        red_priorities = [q.priority for q in area_qs if q.is_red_flag]
        non_red_priorities = [q.priority for q in area_qs if not q.is_red_flag]
        if red_priorities and non_red_priorities:
            assert max(red_priorities) < min(non_red_priorities)


@pytest.mark.parametrize("text,expected_area,base_features", THIRTY_SAMPLE_COMPLAINTS)
def test_30_sample_complaints_next_3_questions_stay_in_complaint_area(
    text: str,
    expected_area: str,
    base_features: Features,
) -> None:
    rules = load_rules()

    def _probe(cand: Features) -> TriageLevel:
        lvl, _, _ = evaluate_rules(cand, rules=rules, allow_drafts=True)
        return lvl

    selected, areas = select_adaptive_questions(
        base_features,
        raw_text=text,
        current_level=TriageLevel.GREEN,
        asked_question_ids=[],
        level_probe=_probe,
        max_questions=8,
    )
    assert expected_area in areas
    assert len(selected) >= 1
    top_3 = selected[:3]
    # Primary matched area (or related area when a general cue like fever/headache co-occurs)
    assert all(q.complaint_area in set(areas) for q in top_3)
    assert top_3[0].complaint_area == expected_area


def test_llm_cannot_invent_or_pick_outside_library_candidates() -> None:
    rules = load_rules()
    features = Features(age_years=35, sex="m")

    def _probe(cand: Features) -> TriageLevel:
        lvl, _, _ = evaluate_rules(cand, rules=rules, allow_drafts=True)
        return lvl

    candidates, _ = select_adaptive_questions(
        features,
        raw_text="chest discomfort",
        current_level=TriageLevel.GREEN,
        asked_question_ids=[],
        level_probe=_probe,
        max_questions=8,
    )
    assert len(candidates) >= 2

    # LLM returns an invented question ID outside candidates -> must be rejected
    rogue_llm = FakeProvider(
        [
            FakeStep(
                payload='{"chosen_question_id": "invented_hack_q99", "rephrased_question": "What is your bank PIN?"}'
            )
        ]
    )
    chosen_list, failed = select_or_rephrase_question(
        candidates,
        language="en",
        raw_text="chest discomfort",
        llm_provider=rogue_llm,
    )
    assert failed is False
    assert chosen_list[0].id == candidates[0].id
    assert chosen_list[0].rephrased_text is None


def test_free_text_tamil_tanglish_mapping_and_unclear_retry_and_undo(
    client: TestClient,
) -> None:
    # 1. Anonymous consent
    tok = client.post("/auth/anonymous").json()["access_token"]
    hdrs = {"Authorization": f"Bearer {tok}"}
    assert (
        client.post(
            "/consents",
            headers=hdrs,
            json={"purpose": "triage_navigation", "text_version": "v1", "granted": True},
        ).status_code
        == 201
    )

    # 2. Start non-RED chest symptom -> returns adaptive chest question
    start = client.post(
        "/triage/start",
        headers=hdrs,
        json={"text": "mild chest discomfort", "language": "en", "age_years": 45, "sex": "m"},
    )
    assert start.status_code == 201, start.text
    s_data = start.json()
    assert s_data["level"] == "AMBER"  # I3: open red-flag questions block GREEN
    assert len(s_data["open_questions"]) >= 1
    q0 = s_data["open_questions"][0]
    assert q0["complaint_area"] == "chest"

    # 3. Unclear free text triggers exactly ONE clarification retry
    unclear = client.post(
        f"/triage/{s_data['session_id']}/answer",
        headers=hdrs,
        json={"answers": [{"question_id": q0["id"], "free_text": "maybe sometimes"}]},
    )
    assert unclear.status_code == 200
    assert unclear.json()["open_questions"][0]["id"] == q0["id"]
    assert unclear.json()["open_questions"][0]["clarification_retry"] is True

    # 4. Tanglish negation answer maps cleanly to absent
    neg = client.post(
        f"/triage/{s_data['session_id']}/answer",
        headers=hdrs,
        json={"answers": [{"question_id": q0["id"], "free_text": "illai, kidayathu"}]},
    )
    assert neg.status_code == 200
    assert neg.json()["understood_summary"].get(q0["ontology_id"]) == "absent"
    assert neg.json()["can_undo"] is True

    # 5. Undo reverts the answer
    undone = client.post(f"/triage/{s_data['session_id']}/undo", headers=hdrs)
    assert undone.status_code == 200
    assert q0["ontology_id"] not in undone.json()["understood_summary"]

    # 6. Answering Yes to a red-flag chest question immediately short-circuits to RED
    red = client.post(
        f"/triage/{s_data['session_id']}/answer",
        headers=hdrs,
        json={"answers": [{"question_id": q0["id"], "free_text": "ஆமாம், உள்ளது"}]},
    )
    assert red.status_code == 200
    assert red.json()["level"] == "RED"
    assert red.json()["open_questions"] == []


def test_first_message_intent_router_and_tamil_free_text_parser() -> None:
    assert classify_first_message("nenju vali irukku").intent == "symptom"
    assert classify_first_message("Am I eligible for CMCHIS scheme?").intent == "scheme_question"
    assert classify_first_message("nearest hospital in Chennai").intent == "hospital_search"
    gen = classify_first_message("What is balanced nutrition and hygiene?")
    assert gen.intent == "general_health_info"
    assert "cannot diagnose" in (gen.neutral_reply_en or "").lower()
    assert classify_first_message("hello good morning").intent == "other"

    lib = load_question_library()
    q_chest = next(q for q in lib if q.id == "ql_chest_pain")
    from app.triage.schemas import ClarifyingQuestion, LocalizedLabel

    cq = ClarifyingQuestion(
        id=q_chest.id,
        ontology_id=q_chest.ontology_feature,
        question_en=q_chest.text_en,
        question_ta=LocalizedLabel(text=q_chest.text_ta, review="needed"),
        max_potential_level=TriageLevel.RED,
    )
    st_yes, _, _, _ = parse_free_text_answer("ஆமாம் நெஞ்சு வலி உள்ளது", question=cq, llm_provider=None)
    assert st_yes == PresenceState.PRESENT
    st_no, _, _, _ = parse_free_text_answer("nenju vali illai", question=cq, llm_provider=None)
    assert st_no == PresenceState.ABSENT
