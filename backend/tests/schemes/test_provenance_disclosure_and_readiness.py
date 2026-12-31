"""Tests for scheme provenance proposals, verdict disclosure labels, manifest refusal, and /health data_readiness."""

from pathlib import Path
import secrets

from fastapi.testclient import TestClient
import pytest
import yaml

from app.core.config import Settings
from app.core.database import Base, create_db_engine, create_session_factory
from app.facilities.manifest_guard import check_import_manifest
from app.main import create_app
from app.models.facility import Facility
from app.schemes.eligibility import (
    HouseholdProfile,
    SchemeRuleSpec,
    evaluate_scheme,
    load_scheme_rules,
)


def test_verdict_labels_for_draft_and_verified_rules(tmp_path: Path) -> None:
    draft_rule = SchemeRuleSpec(
        id="draft_test",
        name="Draft Test Scheme",
        level="state",
        criteria={"mode": "all", "conditions": [{"field": "state", "op": "eq", "value": "Tamil Nadu"}]},
        source_url="Source unknown",
        last_verified="TO VERIFY",
        proposed_source_url="https://esic.gov.in/",
        proposed_on="2026-12-31",
        status="draft",
    )
    verdict_draft = evaluate_scheme(draft_rule, HouseholdProfile(state="Tamil Nadu"))
    assert verdict_draft.status == "eligible"
    assert verdict_draft.provenance_label.startswith("Based on unverified criteria")
    assert "2026-12-31" in verdict_draft.provenance_label

    verified_rule = SchemeRuleSpec(
        id="verified_test",
        name="Verified Test Scheme",
        level="state",
        criteria={"mode": "all", "conditions": [{"field": "state", "op": "eq", "value": "Tamil Nadu"}]},
        source_url="https://esic.gov.in/",
        last_verified="2026-12-31",
        status="approved",
        verified_by="Dr. Ananya",
        verified_at="2026-12-31T10:00:00+00:00",
    )
    verdict_verified = evaluate_scheme(verified_rule, HouseholdProfile(state="Tamil Nadu"))
    assert verdict_verified.status == "eligible"
    assert verdict_verified.provenance_label == "Verified on 2026-12-31 by Dr. Ananya"


def test_api_no_eligible_verdict_without_provenance_label(tmp_path: Path) -> None:
    db_path = tmp_path / "elig.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        jwt_secret=secrets.token_hex(32),
        llm_provider="none",
        allow_external_llm=False,
    )
    engine = create_db_engine(settings.database_url)
    Base.metadata.create_all(bind=engine)
    engine.dispose()

    app = create_app(settings=settings)
    with TestClient(app) as client:
        res = client.post(
            "/schemes/eligibility",
            json={"state": "Tamil Nadu", "ration_card_type": "PHH", "annual_income_inr": 50000},
        )
        assert res.status_code == 200
        results = res.json()["results"]
        assert results
        for item in results:
            label = item.get("provenance_label", "")
            assert label.startswith("Based on unverified criteria") or label.startswith("Verified on ")
            if item["status"] == "eligible":
                assert label


def test_proposals_never_change_status_or_source_url() -> None:
    load_scheme_rules.cache_clear()
    rules = load_scheme_rules()
    assert len(rules) == 23
    for r in rules:
        assert r.proposed_on == "2026-12-31"
        assert r.status == "draft"
        assert r.source_url in {"Source unknown", "TO VERIFY"}
        assert r.last_verified == "TO VERIFY"


def test_import_refuses_incomplete_manifest() -> None:
    repo_root = Path(__file__).resolve().parents[3]
    import_csv = repo_root / "data" / "imports" / "empanelment_registry.csv"
    manifest_yaml = repo_root / "data" / "imports" / "MANIFEST.yaml"
    if not import_csv.exists() or not manifest_yaml.exists():
        pytest.skip("data/imports files not present")

    with pytest.raises(ValueError, match="TO FILL"):
        check_import_manifest(
            import_csv,
            allow_unknown_source=False,
            manifest_path=manifest_yaml,
        )


def test_health_data_readiness_matches_database(tmp_path: Path) -> None:
    db_path = tmp_path / "readiness.db"
    settings = Settings(
        database_url=f"sqlite:///{db_path.as_posix()}",
        jwt_secret=secrets.token_hex(32),
        llm_provider="none",
        allow_external_llm=False,
    )
    engine = create_db_engine(settings.database_url)
    Base.metadata.create_all(bind=engine)
    sf = create_session_factory(engine)
    with sf() as db:
        db.add_all(
            [
                Facility(
                    id="f1",
                    code="F1",
                    name="Mapped Clinic",
                    district="Chennai",
                    facility_type="clinic",
                    facility_class="clinic",
                    confidence_tier="mapped",
                    lat=13.08,
                    lon=80.27,
                ),
                Facility(
                    id="f2",
                    code="F2",
                    name="Listed Hospital",
                    district="Chennai",
                    facility_type="general_hospital",
                    facility_class="general_hospital",
                    confidence_tier="listed",
                    lat=13.09,
                    lon=80.28,
                ),
            ]
        )
        db.commit()
    engine.dispose()

    app = create_app(settings=settings)
    with TestClient(app) as client:
        health = client.get("/health").json()
        dr = health["data_readiness"]
        assert dr["scheme_rules"] == {"verified": 0, "draft": 23, "total": 23}
        assert dr["facilities_by_tier"] == {"verified": 0, "listed": 1, "mapped": 1, "total": 2}
        assert dr["empanelment_imported"] is True
        assert "semantic_search_available" in dr["embedding_index"]
        assert "chunks_indexed" in dr["embedding_index"]
