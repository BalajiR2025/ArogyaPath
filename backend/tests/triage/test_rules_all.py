"""Two unit tests (fires, does not fire) per YAML rule plus high-risk escalation tests."""

import pytest

from app.triage.engine import evaluate_rules, is_high_risk_patient, rule_matches
from app.triage.loader import load_rules
from app.triage.schemas import Features, PresenceState, RuleSpec, TriageLevel

ALL_RULES = load_rules()


def _age_for_group(age_group: str) -> float | None:
    return {
        "any": 30.0,
        "infant_under_3m": 0.1,
        "under_5": 3.0,
        "child": 10.0,
        "adult": 30.0,
        "over_60": 68.0,
    }[age_group]


def _make_firing_features(rule: RuleSpec) -> Features:
    when = rule.when
    symptoms: dict[str, PresenceState] = {}
    for sid in when.all_symptoms:
        symptoms[sid] = PresenceState.PRESENT
    if when.any_symptom:
        symptoms[when.any_symptom[0]] = PresenceState.PRESENT

    duration_hours = 12.0
    if when.duration is not None:
        if when.duration.min_hours is not None:
            duration_hours = when.duration.min_hours + 1.0
        elif when.duration.max_hours is not None:
            duration_hours = max(0.0, when.duration.max_hours - 1.0)

    return Features(
        age_years=_age_for_group(when.age_group),
        sex="f" if when.sex == "any" else when.sex,
        pregnant=when.pregnant,
        duration_hours=duration_hours,
        severity="mild" if when.severity == "any" else when.severity,
        symptoms=symptoms,
    )


def _make_non_firing_features(rule: RuleSpec) -> Features:
    when = rule.when
    symptoms: dict[str, PresenceState] = {}
    for sid in [*when.all_symptoms, *when.any_symptom]:
        symptoms[sid] = PresenceState.ABSENT

    return Features(
        age_years=_age_for_group(when.age_group),
        sex="f" if when.sex == "any" else when.sex,
        pregnant=when.pregnant,
        duration_hours=1.0,
        severity="mild" if when.severity == "any" else when.severity,
        symptoms=symptoms,
    )


@pytest.mark.parametrize("rule", ALL_RULES, ids=lambda r: r.id)
def test_rule_fires_when_conditions_met(rule: RuleSpec) -> None:
    features = _make_firing_features(rule)
    assert rule_matches(rule, features) is True

    _, hits, _ = evaluate_rules(features, rules=[rule])
    assert len(hits) == 1
    assert hits[0].rule_id == rule.id
    assert hits[0].version == rule.version


@pytest.mark.parametrize("rule", ALL_RULES, ids=lambda r: r.id)
def test_rule_does_not_fire_when_symptoms_absent(rule: RuleSpec) -> None:
    features = _make_non_firing_features(rule)
    assert rule_matches(rule, features) is False

    level, hits, _ = evaluate_rules(features, rules=[rule])
    assert hits == []
    assert level == TriageLevel.GREEN


def test_high_risk_amber_escalation_respects_rule_flag() -> None:
    # BREATH_006 has escalate_if_high_risk=True
    breath_rule = next(r for r in ALL_RULES if r.id == "BREATH_006")
    # OTHER_004 has escalate_if_high_risk=False
    fever_rule = next(r for r in ALL_RULES if r.id == "OTHER_004")

    adult = Features(age_years=30, sex="m", symptoms={"shortness_of_breath": PresenceState.PRESENT})
    assert is_high_risk_patient(adult) is False
    lvl_adult, hits_adult, _ = evaluate_rules(adult, rules=[breath_rule])
    assert lvl_adult == TriageLevel.AMBER
    assert hits_adult[0].escalated_for_high_risk is False

    for high_risk in [
        Features(age_years=28, sex="f", pregnant=True, symptoms={"shortness_of_breath": PresenceState.PRESENT}),
        Features(age_years=3, sex="f", symptoms={"shortness_of_breath": PresenceState.PRESENT}),
        Features(age_years=65, sex="m", symptoms={"shortness_of_breath": PresenceState.PRESENT}),
    ]:
        assert is_high_risk_patient(high_risk) is True
        lvl, hits, _ = evaluate_rules(high_risk, rules=[breath_rule])
        assert lvl == TriageLevel.RED
        assert hits[0].escalated_for_high_risk is True

    # Rule without escalate_if_high_risk stays AMBER even for high-risk patient
    elderly_fever = Features(age_years=70, sex="m", symptoms={"high_fever": PresenceState.PRESENT})
    lvl_fever, hits_fever, _ = evaluate_rules(elderly_fever, rules=[fever_rule])
    assert lvl_fever == TriageLevel.AMBER
    assert hits_fever[0].escalated_for_high_risk is False
