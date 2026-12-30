"""Tests for adaptive area-scoped questioning and structured YAML advice."""

import pytest

from app.core.security import Principal, Role
from app.models.triage import TriageSession
from app.triage.advice import load_advice_templates
from app.triage.questions import select_adaptive_questions
from app.triage.schemas import Features, PresenceState, TriageLevel
from app.triage.service import TriageService
from app.schemas.triage import ClarifyingAnswerItem, TriageAnswerRequest, TriageStartRequest


FIFTEEN_CONVERSATIONS = [
    ("TA_CHEST", "ta", "லேசான நெஞ்சு அசௌகரியம் உள்ளது", {"chest"}),
    ("TA_BREATHING", "ta", "நேற்றிரவு முதல் மூச்சு விடுவதில் சிரமம் மற்றும் இருமல்", {"breathing"}),
    ("TA_ABDOMEN", "ta", "வயிற்று வலி மற்றும் வாந்தி உள்ளது", {"abdomen"}),
    ("TA_FEVER", "ta", "இரண்டு நாட்களாக காய்ச்சல் மற்றும் உடல் வலி", {"fever_and_infection"}),
    ("TA_PREGNANCY", "ta", "கர்ப்ப காலத்தில் இடுப்பு வலி உள்ளது", {"pregnancy"}),
    ("TG_HEAD", "en", "thalai vali romba irukku nethu irunthu", {"head_and_nerves"}),
    ("TG_INJURY", "en", "keela vilunthu kaal la deep cut aagiduchu", {"injury_and_bleeding"}),
    ("TG_CHILD", "en", "kuzhanthai 3 vayathu kaichal romba aluguthu", {"child_under_5", "fever_and_infection"}),
    ("TG_DIABETES", "en", "sugar low aagi mayakkam varuthu", {"diabetes_and_bp", "head_and_nerves"}),
    ("TG_ABDOMEN", "en", "vayiru vali athigama irukku vanthi varuthu", {"abdomen"}),
    ("EN_CHEST", "en", "mild chest discomfort since morning", {"chest"}),
    ("EN_BREATHING", "en", "cough and wheezing since yesterday", {"breathing"}),
    ("EN_HEAD", "en", "headache and feeling dizzy since morning", {"head_and_nerves"}),
    ("EN_FEVER", "en", "fever and chills for two days", {"fever_and_infection"}),
    ("EN_INJURY", "en", "burn on hand from hot oil", {"injury_and_bleeding"}),
]


def _make_service() -> TriageService:
    return TriageService(llm_provider=None, max_questions=8)


def _anon_principal() -> Principal:
    return Principal(subject_id="test_anon_1", subject_type="anonymous", role=Role.PATIENT)


@pytest.mark.parametrize("name,lang,text,expected_areas", FIFTEEN_CONVERSATIONS)
def test_fifteen_conversations_stay_in_area_with_llm_off_and_structured_advice(
    db_session, name: str, lang: str, text: str, expected_areas: set[str]
) -> None:
    svc = _make_service()
    principal = _anon_principal()
    res = svc.start_session(
        db_session,
        principal=principal,
        payload=TriageStartRequest(text=text, language=lang),
    )
    assert res.llm_used is False
    assert set(res.detected_areas) & expected_areas

    steps = 0
    while res.open_questions and steps < 8:
        q = res.open_questions[0]
        assert q.complaint_area in set(res.detected_areas), (
            f"{name}: question {q.id} spilled into {q.complaint_area}"
        )
        assert q.complaint_area != "general"
        if any(q.is_red_flag for q in res.open_questions):
            assert res.level != TriageLevel.GREEN
        res = svc.answer_questions(
            db_session,
            session=db_session.get(TriageSession, res.session_id),
            principal=principal,
            payload=TriageAnswerRequest(
                answers=[ClarifyingAnswerItem(question_id=q.id, answer=False)]
            ),
        )
        steps += 1

    assert res.advice is not None
    assert res.advice.what_i_understood
    assert res.advice.level_and_why
    assert res.advice.what_to_do_now
    assert res.advice.warning_signs
    assert res.advice.when_to_go_to_hospital
    assert res.advice.facility_type
    if res.level == TriageLevel.GREEN:
        assert res.advice.home_care
    else:
        assert res.advice.home_care is None


def test_red_short_circuits_immediately_and_omits_home_care(db_session) -> None:
    svc = _make_service()
    principal = _anon_principal()
    res = svc.start_session(
        db_session,
        principal=principal,
        payload=TriageStartRequest(text="mild chest discomfort since morning", language="en"),
    )
    assert res.open_questions
    q = res.open_questions[0]
    res = svc.answer_questions(
        db_session,
        session=db_session.get(TriageSession, res.session_id),
        principal=principal,
        payload=TriageAnswerRequest(
            answers=[ClarifyingAnswerItem(question_id=q.id, answer=True)]
        ),
    )
    if res.level == TriageLevel.RED:
        assert res.open_questions == []
        assert res.advice is not None
        assert res.advice.home_care is None


def test_green_impossible_while_red_flag_question_open(db_session) -> None:
    svc = _make_service()
    principal = _anon_principal()
    res = svc.start_session(
        db_session,
        principal=principal,
        payload=TriageStartRequest(text="fever and chills for two days", language="en"),
    )
    assert any(q.is_red_flag for q in res.open_questions)
    assert res.level != TriageLevel.GREEN


def test_all_advice_templates_have_required_sections_and_green_only_home_care() -> None:
    templates = load_advice_templates()
    assert len(templates) >= 14
    for area, doc in templates.items():
        assert doc.get("review") in {"needed", "approved"}
        levels = doc["levels"]
        for lvl in ("RED", "AMBER", "GREEN"):
            block = levels[lvl]
            for field in (
                "level_and_why",
                "what_to_do_now",
                "warning_signs",
                "when_to_go_to_hospital",
                "facility_type",
            ):
                assert block.get(f"{field}_en"), f"{area}.{lvl}.{field}_en missing"
                assert block.get(f"{field}_ta"), f"{area}.{lvl}.{field}_ta missing"
            if lvl == "GREEN":
                assert block.get("home_care_en")
                assert block.get("home_care_ta")
            else:
                assert "home_care_en" not in block
                assert "home_care_ta" not in block


def test_amber_does_not_stop_area_questions_early() -> None:
    features = Features(symptoms={"high_fever": PresenceState.PRESENT}, extraction_complete=True)
    selected, areas = select_adaptive_questions(
        features,
        raw_text="high fever since yesterday",
        current_level=TriageLevel.AMBER,
        asked_question_ids=[],
        level_probe=lambda _f: TriageLevel.AMBER,
        max_questions=8,
    )
    assert "fever_and_infection" in areas
    assert len(selected) > 0
    assert all(q.complaint_area in areas for q in selected)
