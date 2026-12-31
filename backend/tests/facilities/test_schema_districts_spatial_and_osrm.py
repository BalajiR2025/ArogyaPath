"""Tests for 38 TN districts, aliases, spatial bounds, dead overpass_url removal, and OSRM vs estimated."""

from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import httpx
import pytest

from app.core.config import Settings
from app.facilities.districts import (
    SERVICE_DISTRICTS_DEFAULT,
    TN_DISTRICTS,
    check_point_in_district,
    is_within_tamil_nadu,
    normalise_district,
)
from app.facilities.importer import FacilityCSVRow, import_facilities_csv
from app.facilities.index import FacilityRecord
from app.facilities.recommender import recommend_facilities
from app.triage.schemas import TriageLevel


def test_canonical_38_districts_and_aliases() -> None:
    assert len(TN_DISTRICTS) == 38
    assert len(SERVICE_DISTRICTS_DEFAULT) == 20
    assert normalise_district("Kanchipuram") == "Kancheepuram"
    assert normalise_district("Thiruvallur") == "Tiruvallur"
    assert normalise_district("Tirupattur") == "Tirupathur"
    assert normalise_district("Viluppuram") == "Villupuram"
    assert normalise_district("Thiruvannamalai") == "Tiruvannamalai"
    assert normalise_district("Vellore District") == "Vellore"
    assert normalise_district("Atlantis") is None


def test_spatial_bounding_box_and_point_in_district() -> None:
    assert is_within_tamil_nadu(13.0827, 80.2707) is True
    assert is_within_tamil_nadu(28.6139, 77.2090) is False  # Delhi
    ok_chennai, dist = check_point_in_district(13.0827, 80.2707, "Chennai")
    assert ok_chennai is True and dist is not None and dist < 5.0
    ok_mismatch, dist_cbe = check_point_in_district(11.0168, 76.9558, "Chennai")
    assert ok_mismatch is False and dist_cbe is not None and dist_cbe > 300.0


def test_importer_normalises_aliases_and_rejects_out_of_state_and_unmapped() -> None:
    base = {
        "name": "Test Clinic",
        "type": "PHC",
        "lat": 12.8342,
        "lon": 79.7036,
        "district": "Kanchipuram",
        "open_24x7": True,
        "source_url": "https://example.org/fac",
        "last_verified": datetime.now(timezone.utc).isoformat(),
    }
    row = FacilityCSVRow.model_validate(base)
    assert row.district == "Kancheepuram"

    with pytest.raises(ValueError, match="Unmapped Tamil Nadu district"):
        FacilityCSVRow.model_validate({**base, "district": "UnknownPlace"})

    with pytest.raises(ValueError, match="outside Tamil Nadu"):
        FacilityCSVRow.model_validate({**base, "lat": 28.6139, "lon": 77.2090})


def test_directory_district_filter_normalises_aliases(client, db_session, tmp_path: Path) -> None:
    csv_file = tmp_path / "fac.csv"
    csv_file.write_text(
        "name,type,facility_class,confidence_tier,lat,lon,district,open_24x7,capabilities,schemes_accepted,source_url,last_verified\n"
        "Kanchi GH,district,general_hospital,listed,12.8342,79.7036,Kanchipuram,true,emergency;general_medicine,CMCHIS,https://example.org/1,2026-12-01T00:00:00Z\n",
        encoding="utf-8",
    )
    import_facilities_csv(db_session, csv_file)
    db_session.commit()
    client.app.state.facility_index.refresh_from_db(db_session)

    resp = client.get("/facilities/directory?district=Kanchipuram")
    assert resp.status_code == 200
    items = resp.json()["facilities"]
    assert len(items) == 1
    assert items[0]["district"] == "Kancheepuram"


def test_overpass_url_removed_from_settings() -> None:
    settings = Settings()
    assert not hasattr(settings, "overpass_url")
    assert len(settings.service_districts) == 20
    assert settings.facility_districts == settings.service_districts


def test_osrm_vs_estimated_travel_time_labels() -> None:
    rec = FacilityRecord(
        id="f1",
        code="f1",
        name="Chennai GH",
        facility_type="district",
        facility_class="general_hospital",
        confidence_tier="verified",
        district="Chennai",
        address=None,
        pincode=None,
        phone="044-12345678",
        lat=13.0827,
        lon=80.2707,
        is_24x7=True,
        accepts_108=True,
        is_major=True,
        capabilities=frozenset({"emergency"}),
        schemes_accepted=("CMCHIS",),
        sources=({"name": "Src", "url": "https://example.org", "retrieved_at": "2026-12-01"},),
        source_url="https://example.org",
        verified_by="admin",
        verified_at=datetime.now(timezone.utc),
        last_verified=datetime.now(timezone.utc),
    )

    # 1. Estimated path (no OSRM_URL)
    est_res = recommend_facilities(
        [rec],
        level=TriageLevel.RED,
        need="general",
        lat=13.05,
        lon=80.25,
        osrm_url="",
    )
    assert est_res.recommendations[0].travel_time_estimated is True
    assert est_res.recommendations[0].travel_time_source == "estimated"
    assert "estimated" in est_res.recommendations[0].reason

    # 2. OSRM path (OSRM_URL set and returning route)
    fake_resp = httpx.Response(
        200,
        json={"routes": [{"distance": 6400.0, "duration": 720.0}]},
    )
    with patch("app.facilities.recommender.httpx.Client") as mock_cls:
        mock_cls.return_value.__enter__.return_value.get.return_value = fake_resp
        osrm_res = recommend_facilities(
            [rec],
            level=TriageLevel.RED,
            need="general",
            lat=13.05,
            lon=80.25,
            osrm_url="http://osrm.local:5000",
        )
    assert osrm_res.recommendations[0].travel_time_estimated is False
    assert osrm_res.recommendations[0].travel_time_source == "osrm"
    assert osrm_res.recommendations[0].distance_km == 6.4
    assert osrm_res.recommendations[0].estimated_minutes == 12.0
    assert "OSRM" in osrm_res.recommendations[0].reason
