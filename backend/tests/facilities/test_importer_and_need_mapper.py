"""Tests for facility CSV importer validation and triage need mapping."""

from pathlib import Path

import pytest
from pathlib import Path

from sqlalchemy.orm import Session

from app.facilities.importer import (
    import_facilities_csv,
    parse_facility_csv,
)

SYNTHETIC_FIXTURE_CSV = (
    Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_facilities_fixture.csv"
)
from app.facilities.need_mapper import load_need_mapping, resolve_need
from app.models.facility import Facility, FacilityCapability


def test_template_csv_imports_five_synthetic_rows_and_is_idempotent(db_session: Session) -> None:
    rows = parse_facility_csv(SYNTHETIC_FIXTURE_CSV)
    assert len(rows) == 5
    assert all("SYNTHETIC" in r.name for r in rows)

    first = import_facilities_csv(db_session, SYNTHETIC_FIXTURE_CSV)
    assert first.created == 5
    assert first.updated == 0

    second = import_facilities_csv(db_session, SYNTHETIC_FIXTURE_CSV)
    assert second.created == 0
    assert second.updated == 5

    assert db_session.query(Facility).count() == 5
    assert db_session.query(FacilityCapability).count() > 5


def test_importer_rejects_missing_source_url_or_last_verified(tmp_path: Path) -> None:
    missing_source = tmp_path / "no_source.csv"
    missing_source.write_text(
        "name,type,lat,lon,district,phone,open_24x7,capabilities,schemes_accepted,source_url,last_verified\n"
        "SYNTHETIC Bad,PHC,11.1,78.6,Trichy,000,true,emergency,CMCHIS,,2026-11-01T00:00:00Z\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="source_url"):
        parse_facility_csv(missing_source)

    missing_verified = tmp_path / "no_verified.csv"
    missing_verified.write_text(
        "name,type,lat,lon,district,phone,open_24x7,capabilities,schemes_accepted,source_url,last_verified\n"
        "SYNTHETIC Bad,PHC,11.1,78.6,Trichy,000,true,emergency,CMCHIS,https://example.invalid/x,\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="last_verified"):
        parse_facility_csv(missing_verified)


def test_need_mapping_covers_pregnancy_child_cardiac_trauma() -> None:
    mapping = load_need_mapping()
    preg = resolve_need(rule_categories=["pregnancy"], mapping=mapping)
    assert preg.need == "maternity"
    assert set(preg.required_capabilities) >= {"maternity", "cemonc"}

    child = resolve_need(rule_categories=["child_under_5"], mapping=mapping)
    assert child.need == "child"
    assert "paediatric" in child.required_capabilities

    cardiac = resolve_need(symptom_ids=["chest_pain"], mapping=mapping)
    assert cardiac.need == "cardiac"
    assert set(cardiac.required_capabilities) >= {"emergency", "icu"}

    trauma = resolve_need(symptom_ids=["severe_bleeding"], mapping=mapping)
    assert trauma.need == "trauma"
    assert set(trauma.required_capabilities) >= {"emergency", "trauma"}

    tox = resolve_need(symptom_ids=["snake_bite"], mapping=mapping)
    assert tox.need == "toxicology"
    assert set(tox.required_capabilities) >= {"emergency", "toxicology"}
