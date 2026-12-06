"""Deterministic rule evaluation engine for ArogyaPath triage."""

from app.triage.keywords import apply_keyword_matches, match_keywords
from app.triage.loader import load_rules
from app.triage.questions import enforce_green_invariant, select_next_questions
from app.triage.schemas import (
    Features,
    KeywordsDocument,
    PresenceState,
    RuleHitResult,
    RuleSpec,
    TriageEvaluation,
    TriageLevel,
    max_level,
)


def is_high_risk_patient(features: Features) -> bool:
    """Return True if patient is pregnant, under 5 years, or 60+ years."""
    if features.pregnant is True:
        return True
    if features.age_years is not None and (
        features.age_years < 5.0 or features.age_years >= 60.0
    ):
        return True
    return False


def matches_age_group(age_years: float | None, age_group: str) -> bool:
    """Evaluate whether a patient's age satisfies a rule's age_group predicate."""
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


def rule_matches(rule: RuleSpec, features: Features) -> bool:
    """Return True if every condition in rule.when is satisfied by features."""
    when = rule.when
    if not matches_age_group(features.age_years, when.age_group):
        return False
    if when.sex != "any" and features.sex != when.sex:
        return False
    if when.pregnant is not None and features.pregnant is not when.pregnant:
        return False
    if when.severity != "any" and features.severity != when.severity:
        return False

    if when.duration is not None:
        if features.duration_hours is None:
            return False
        if when.duration.min_hours is not None and features.duration_hours < when.duration.min_hours:
            return False
        if when.duration.max_hours is not None and features.duration_hours > when.duration.max_hours:
            return False

    for symptom_id in when.all_symptoms:
        if features.get_state(symptom_id) != PresenceState.PRESENT:
            return False

    if when.any_symptom and not any(
        features.get_state(symptom_id) == PresenceState.PRESENT
        for symptom_id in when.any_symptom
    ):
        return False

    return True


def effective_rule_level(rule: RuleSpec, features: Features) -> tuple[TriageLevel, bool]:
    """Compute effective rule level, applying high-risk AMBER->RED caution where configured."""
    if (
        rule.level == TriageLevel.AMBER
        and rule.when.escalate_if_high_risk
        and is_high_risk_patient(features)
    ):
        return TriageLevel.RED, True
    return rule.level, False


def evaluate_rules(
    features: Features,
    rules: list[RuleSpec] | None = None,
    *,
    allow_drafts: bool = True,
) -> tuple[TriageLevel, list[RuleHitResult], list[str]]:
    """Evaluate active YAML/DB rules against structured Features.

    When allow_drafts is False (production mode), only rules with status == 'approved'
    are evaluated.
    """
    loaded = rules if rules is not None else load_rules()
    if allow_drafts:
        active_rules = [rule for rule in loaded if rule.status != "retired"]
    else:
        active_rules = [rule for rule in loaded if rule.status == "approved"]

    hits: list[RuleHitResult] = []
    reasons: list[str] = []
    highest = TriageLevel.GREEN

    for rule in active_rules:
        if not rule_matches(rule, features):
            continue
        effective_lvl, escalated = effective_rule_level(rule, features)
        hits.append(
            RuleHitResult(
                rule_id=rule.id,
                version=rule.version,
                category=rule.category,
                base_level=rule.level,
                effective_level=effective_lvl,
                escalated_for_high_risk=escalated,
                message_en=rule.message_en,
                message_ta=rule.message_ta.text,
            )
        )
        suffix = " [escalated: high-risk]" if escalated else ""
        reasons.append(f"Rule {rule.id} v{rule.version} ({effective_lvl.value}{suffix}): {rule.message_en}")
        highest = max_level(highest, effective_lvl)

    return highest, hits, reasons


def evaluate_case(
    features: Features,
    *,
    raw_text: str = "",
    asked_question_ids: list[str] | None = None,
    rules: list[RuleSpec] | None = None,
    keywords_doc: KeywordsDocument | None = None,
) -> TriageEvaluation:
    """Run deterministic keyword short-circuit, rule engine, question selection, and I3 guard."""
    loaded_rules = rules if rules is not None else load_rules()
    kw_result = match_keywords(raw_text, keywords_doc=keywords_doc) if raw_text else None
    keywords_level = kw_result.level if kw_result is not None else TriageLevel.GREEN

    merged_features = features
    if kw_result is not None:
        merged_features = features.model_copy(
            update={"symptoms": apply_keyword_matches(features.symptoms, kw_result)}
        )

    rules_level, rule_hits, rule_reasons = evaluate_rules(merged_features, rules=loaded_rules)
    base_level = max_level(rules_level, keywords_level)

    def _probe_level(candidate_features: Features) -> TriageLevel:
        probe_rules_level, _, _ = evaluate_rules(candidate_features, rules=loaded_rules)
        return max_level(probe_rules_level, keywords_level)

    open_questions = select_next_questions(
        merged_features,
        current_level=base_level,
        asked_question_ids=asked_question_ids or [],
        level_probe=_probe_level,
    )

    final_level = enforce_green_invariant(
        base_level=base_level,
        extraction_complete=merged_features.extraction_complete,
        open_questions=open_questions,
    )

    reasons: list[str] = []
    if kw_result is not None:
        reasons.extend(kw_result.reasons)
    reasons.extend(rule_reasons)
    if base_level == TriageLevel.GREEN and final_level == TriageLevel.AMBER:
        reasons.append(
            "Invariant I3: defaulted to AMBER because extraction is incomplete or clarifying questions remain open."
        )

    return TriageEvaluation(
        level=final_level,
        rules_level=rules_level,
        keywords_level=keywords_level,
        rule_hits=rule_hits,
        matched_keyword_ids=kw_result.matched_entry_ids if kw_result is not None else [],
        reasons=reasons,
        open_questions=open_questions,
        extraction_complete=merged_features.extraction_complete,
    )
