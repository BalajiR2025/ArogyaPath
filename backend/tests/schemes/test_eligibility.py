"""Tests for scheme YAML templates and deterministic eligibility across 20 profiles."""

import csv
from pathlib import Path

from app.schemes.eligibility import (
    HouseholdProfile,
    SchemeCondition,
    SchemeCriteria,
    SchemeRuleSpec,
    evaluate_all_schemes,
    evaluate_scheme,
    load_scheme_rules,
)

HOUSEHOLDS_DEV_CSV = Path(__file__).resolve().parents[3] / "evaluation" / "data" / "households_dev.csv"


def _synthetic_verified_rules() -> list[SchemeRuleSpec]:
    return [
        SchemeRuleSpec(
            id="synth_state_ins",
            name="SYNTHETIC State Health Insurance",
            name_ta="மாதிரி மாநில காப்பீட்டுத் திட்டம்",
            level="state",
            criteria=SchemeCriteria(
                mode="all",
                conditions=[
                    SchemeCondition(field="state", op="eq", value="Tamil Nadu"),
                    SchemeCondition(field="ration_card_type", op="in", value=["PHH", "AAY"]),
                    SchemeCondition(field="annual_income_inr", op="lte", value=120000),
                ],
            ),
            documents_required=["Ration card", "Income certificate", "Aadhaar"],
            how_to_apply="Visit district kiosk (synthetic)",
            source_url="https://example.invalid/schemes/synth-state",
            last_verified="2026-11-15",
            status="approved",
        ),
        SchemeRuleSpec(
            id="synth_maternity",
            name="SYNTHETIC Maternity Support",
            name_ta="மாதிரி மகப்பேறு உதவித் திட்டம்",
            level="state",
            criteria=SchemeCriteria(
                mode="all",
                conditions=[
                    SchemeCondition(field="state", op="eq", value="Tamil Nadu"),
                    SchemeCondition(field="pregnant", op="is_true", value=True),
                    SchemeCondition(field="age_years", op="gte", value=19),
                ],
            ),
            documents_required=["PICME number", "Mother-child card"],
            how_to_apply="Register with VHN / PHC (synthetic)",
            source_url="https://example.invalid/schemes/synth-maternity",
            last_verified="2026-11-15",
            status="approved",
        ),
    ]


def test_template_rules_keep_to_verify_without_invented_criteria() -> None:
    rules = [r for r in load_scheme_rules() if r.id in {"cmchis", "pmjay", "mrmbs"}]
    assert {r.id for r in rules} == {"cmchis", "pmjay", "mrmbs"}
    for rule in rules:
        assert rule.status == "draft"
        assert rule.reviewed_by is None
        assert rule.source_url == "TO VERIFY"
        assert rule.last_verified == "TO VERIFY"
        verdict = evaluate_scheme(rule, HouseholdProfile(state="Tamil Nadu"))
        assert verdict.status == "cannot_tell"
        assert verdict.unverified_criteria


def test_eligibility_across_20_synthetic_household_profiles() -> None:
    rules = _synthetic_verified_rules()
    profiles_and_expected: list[tuple[HouseholdProfile, str, str, list[str]]] = [
        # (profile, expected_state_ins, expected_maternity, expected_missing_in_state_ins)
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="PHH", annual_income_inr=80000, age_years=25, pregnant=True), "eligible", "eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="AAY", annual_income_inr=50000, age_years=32, pregnant=False), "eligible", "not_eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="PHH", annual_income_inr=120000, age_years=19, pregnant=True), "eligible", "eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="PHH", annual_income_inr=120001, age_years=24, pregnant=True), "not_eligible", "eligible", []),
        (HouseholdProfile(state="Kerala", ration_card_type="PHH", annual_income_inr=60000, age_years=26, pregnant=True), "not_eligible", "not_eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="NPHH", annual_income_inr=90000, age_years=40, pregnant=False), "not_eligible", "not_eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="PHH", annual_income_inr=None, age_years=28, pregnant=True), "cannot_tell", "eligible", ["annual_income_inr"]),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type=None, annual_income_inr=75000, age_years=22, pregnant=None), "cannot_tell", "cannot_tell", ["ration_card_type"]),
        (HouseholdProfile(state=None, ration_card_type="PHH", annual_income_inr=60000, age_years=30, pregnant=True), "cannot_tell", "cannot_tell", ["state"]),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="PHH", annual_income_inr=70000, age_years=17, pregnant=True), "eligible", "not_eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="AAY", annual_income_inr=100000, age_years=65, pregnant=False), "eligible", "not_eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="NONE", annual_income_inr=40000, age_years=29, pregnant=True), "not_eligible", "eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="PHH", annual_income_inr=95000, age_years=None, pregnant=True), "eligible", "cannot_tell", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="PHH", annual_income_inr=110000, age_years=35, pregnant=None), "eligible", "cannot_tell", []),
        (HouseholdProfile(state="Andhra Pradesh", ration_card_type="AAY", annual_income_inr=50000, age_years=27, pregnant=True), "not_eligible", "not_eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="AAY", annual_income_inr=0, age_years=21, pregnant=True), "eligible", "eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type=None, annual_income_inr=None, age_years=25, pregnant=False), "cannot_tell", "not_eligible", ["ration_card_type", "annual_income_inr"]),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="PHH", annual_income_inr=250000, age_years=18, pregnant=True), "not_eligible", "not_eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="PHH", annual_income_inr=85000, age_years=3, pregnant=False), "eligible", "not_eligible", []),
        (HouseholdProfile(state="Tamil Nadu", ration_card_type="AAY", annual_income_inr=115000, age_years=26, pregnant=True), "eligible", "eligible", []),
    ]
    assert len(profiles_and_expected) == 20

    for idx, (profile, exp_ins, exp_mat, exp_missing) in enumerate(profiles_and_expected):
        verdicts = {v.scheme_id: v for v in evaluate_all_schemes(profile, rules=rules)}
        assert verdicts["synth_state_ins"].status == exp_ins, f"Profile {idx} state_ins mismatch"
        assert verdicts["synth_state_ins"].missing_fields == exp_missing
        assert verdicts["synth_maternity"].status == exp_mat, f"Profile {idx} maternity mismatch"
        assert verdicts["synth_state_ins"].source_url.startswith("https://")
        assert verdicts["synth_state_ins"].last_verified == "2026-11-15"


def test_optional_households_dev_csv_if_provided() -> None:
    if not HOUSEHOLDS_DEV_CSV.exists():
        return
    with HOUSEHOLDS_DEV_CSV.open("r", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    assert len(rows) >= 20
    for row in rows:
        profile = HouseholdProfile(
            state=row.get("state") or None,
            ration_card_type=row.get("ration_card_type") or None,
            income_band=row.get("income_band") or None,
            pregnant=(
                True
                if str(row.get("pregnant", "")).lower() == "true"
                else False if str(row.get("pregnant", "")).lower() == "false" else None
            ),
            age_years=float(row["age_years"]) if row.get("age_years") else None,
        )
        verdicts = evaluate_all_schemes(profile)
        assert len(verdicts) >= 1
