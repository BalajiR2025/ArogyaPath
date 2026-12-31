"""Tests for scheme converter, 3 profiles per scheme, draft/verified rules, and hospital links."""

from pathlib import Path
import json

import pytest

from app.core.security import Role, create_access_token
from app.schemes.eligibility import (
    HouseholdProfile,
    evaluate_scheme,
    load_scheme_rules,
)
from scripts.import_schemes import convert_schemes_file


def test_converter_on_sample_file_writes_rules_corpus_and_gaps(tmp_path: Path) -> None:
    imports_dir = tmp_path / "data" / "imports"
    imports_dir.mkdir(parents=True)
    schemes_json = imports_dir / "healthcare_schemes.json"
    schemes_json.write_text(
        json.dumps(
            [
                {
                    "scheme_id": "scheme_sample_tn",
                    "scheme_name": "Sample TN Maternity Scheme",
                    "department": "Health",
                    "state": "Tamil Nadu",
                    "official_url": "https://example.gov.in/maternity",
                    "benefits_summary": "Maternity support",
                    "coverage_amount_inr": "18000",
                    "eligibility_criteria": {
                        "income_limit_per_annum_inr": "No income ceiling",
                        "age_group": "All Ages",
                        "target_beneficiaries": "Pregnant women",
                        "required_documents": ["Aadhaar", "PICME ID"],
                    },
                    "chunks": ["Official text chunk 1."],
                    "how_to_apply_steps": ["Register at PHC"],
                }
            ]
        ),
        encoding="utf-8",
    )
    rules_dir = tmp_path / "rules"
    corpus_dir = tmp_path / "corpus"
    gaps_path = tmp_path / "scheme_gaps.md"

    summary = convert_schemes_file(
        schemes_json=schemes_json,
        rules_dir=rules_dir,
        corpus_dir=corpus_dir,
        gaps_path=gaps_path,
        allow_unknown_source=True,
    )
    assert summary["scheme_count"] == 1
    assert (rules_dir / "scheme_sample_tn.yaml").exists()
    assert (corpus_dir / "scheme_sample_tn_official_note.txt").exists()
    assert "TO VERIFY" in gaps_path.read_text(encoding="utf-8")


def _imported_rules():
    load_scheme_rules.cache_clear()
    return [r for r in load_scheme_rules() if r.id.startswith("scheme_")]


def test_three_profiles_per_imported_scheme_and_cannot_tell_only_when_missing() -> None:
    rules = _imported_rules()
    assert len(rules) == 20

    for rule in rules:
        # 1. Eligible profile (all required fields satisfied)
        eligible_prof = HouseholdProfile(
            state="Tamil Nadu",
            age_years=72,
            pregnant=True,
            annual_income_inr=15000.0,
        )
        v_ok = evaluate_scheme(rule, eligible_prof)
        assert v_ok.status == "eligible", f"{rule.id} expected eligible, got {v_ok.status}: {v_ok.reasons}"
        assert v_ok.rule_status == "draft"

        # 2. Not eligible profile (violate at least one condition)
        if any(c.field == "pregnant" for c in rule.criteria.conditions):
            not_elig_prof = HouseholdProfile(state="Tamil Nadu", age_years=72, pregnant=False, annual_income_inr=15000.0)
        elif any(c.field == "age_years" for c in rule.criteria.conditions):
            not_elig_prof = HouseholdProfile(state="Tamil Nadu", age_years=25, pregnant=True, annual_income_inr=15000.0)
        elif any(c.field == "annual_income_inr" for c in rule.criteria.conditions):
            not_elig_prof = HouseholdProfile(state="Tamil Nadu", age_years=72, pregnant=True, annual_income_inr=500000.0)
        else:
            not_elig_prof = HouseholdProfile(state="Karnataka", age_years=72, pregnant=True, annual_income_inr=15000.0)
        v_no = evaluate_scheme(rule, not_elig_prof)
        assert v_no.status == "not_eligible", f"{rule.id} expected not_eligible, got {v_no.status}"

        # 3. Missing field profile -> cannot_tell naming the missing field
        first_field = rule.criteria.conditions[0].field
        kwargs = {"state": "Tamil Nadu", "age_years": 72, "pregnant": True, "annual_income_inr": 15000.0}
        kwargs[first_field] = None
        missing_prof = HouseholdProfile(**kwargs)
        v_miss = evaluate_scheme(rule, missing_prof)
        assert v_miss.status == "cannot_tell"
        assert first_field in v_miss.missing_fields


def test_admin_verify_scheme_rule_and_hospital_link(client, test_settings, tmp_path: Path, monkeypatch) -> None:
    # Copy one draft rule into tmp_path so test doesn't mutate repo YAML
    import shutil
    from app.schemes import eligibility as elig_mod

    tmp_rules = tmp_path / "rules"
    tmp_rules.mkdir()
    src = Path(elig_mod.RULES_DIR) / "scheme_tn01.yaml"
    shutil.copy(src, tmp_rules / "scheme_tn01.yaml")
    monkeypatch.setattr(elig_mod, "RULES_DIR", tmp_rules)
    elig_mod.load_scheme_rules.cache_clear()

    from app.core.security import hash_password
    from app.models.auth import User

    with client.app.state.session_factory() as db_sess:
        db_sess.add(
            User(
                id="admin-verifier",
                username="admin-verifier",
                email="admin-verifier@example.invalid",
                password_hash=hash_password("TestAdminPass123!"),
                role=Role.ADMIN.value,
                is_active=True,
            )
        )
        db_sess.commit()

    login_resp = client.post(
        "/auth/login",
        json={"username": "admin-verifier", "password": "TestAdminPass123!"},
    )
    assert login_resp.status_code == 200, login_resp.text
    admin_tok = login_resp.json()["access_token"]
    resp = client.post(
        "/admin/schemes/rules/scheme_tn01/verify",
        headers={"Authorization": f"Bearer {admin_tok}"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["rule_status"] == "approved"
    assert body["verified_by"] == "admin-verifier"
    assert body["verified_at"]

    # Eligibility response reflects approved + hospital_scheme_name
    elig_resp = client.post(
        "/schemes/eligibility",
        json={"state": "Tamil Nadu", "age_years": 35, "pregnant": False},
    )
    assert elig_resp.status_code == 200
    tn01 = next(r for r in elig_resp.json()["results"] if r["scheme_id"] == "scheme_tn01")
    assert tn01["rule_status"] == "approved"
    assert tn01["hospital_scheme_name"] == "CMCHIS"
    elig_mod.load_scheme_rules.cache_clear()
