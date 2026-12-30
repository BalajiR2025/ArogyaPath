"""Tests for 20-district northern TN facility expansion: dedupe, is_major, completeness, pagination, and <300ms emergency lookup."""

from datetime import datetime, timezone
from pathlib import Path
import time

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.database import Base
from app.facilities.index import FacilityIndex, FacilityRecord
from app.main import create_app
from scripts.collect_facilities.completeness import (
    check_major_hospital_completeness,
    write_missing_major_hospitals_csv,
)
from scripts.collect_facilities.merge_and_dedupe import merge_and_dedupe_facilities
from scripts.collect_facilities.schema import RawFacilityCandidate, SourceRecord


def _cand(
    name: str,
    district: str,
    lat: float,
    lon: float,
    *,
    f_class: str = "clinic",
    f_type: str = "private",
    is_major: bool = False,
    caps: list[str] | None = None,
) -> RawFacilityCandidate:
    now = datetime.now(timezone.utc)
    return RawFacilityCandidate(
        name=name,
        facility_class=f_class,  # type: ignore[arg-type]
        facility_type=f_type,
        district=district,
        lat=lat,
        lon=lon,
        open_24x7=is_major,
        is_major=is_major,
        capabilities=caps or [],
        sources=[SourceRecord(name="OSM", url="https://osm.org/test", retrieved_at=now.isoformat())],
        last_verified=now,
    )


def test_dedupe_and_is_major_across_20_districts() -> None:
    cands = [
        _cand("Coimbatore Medical College Hospital", "Coimbatore", 11.001, 76.961, f_class="medical_college", f_type="medical_college", is_major=True),
        _cand("Coimbatore Medical College", "Coimbatore", 11.0012, 76.9612, f_class="general_hospital", f_type="district"),
        _cand("Salem District HQ Hospital", "Salem", 11.651, 78.151, f_class="general_hospital", f_type="district", is_major=True),
        _cand("Local Clinic Salem", "Salem", 11.670, 78.170, f_class="clinic", f_type="private", is_major=False),
        _cand("Vellore Multispeciality Hospital", "Vellore", 12.920, 79.130, f_class="multispeciality_hospital", f_type="private", is_major=True),
    ]
    res = merge_and_dedupe_facilities(cands)
    assert res.merged_duplicate_count == 1
    assert len(res.merged) == 4
    by_name = {m.name: m for m in res.merged}
    assert by_name["Coimbatore Medical College Hospital"].is_major is True
    assert by_name["Salem District HQ Hospital"].is_major is True
    assert by_name["Vellore Multispeciality Hospital"].is_major is True
    assert by_name["Local Clinic Salem"].is_major is False


def test_major_hospital_completeness_and_missing_csv(tmp_path: Path) -> None:
    cands = [
        _cand("Government Medical College Hospital Salem", "Salem", 11.65, 78.15, f_class="medical_college", f_type="medical_college", is_major=True),
        _cand("Government Mohan Kumaramangalam Medical College Hospital Salem", "Salem", 11.66, 78.16, f_class="medical_college", f_type="medical_college", is_major=True),
    ]
    merged = merge_and_dedupe_facilities(cands).merged
    wiki = [
        _cand("Government District Headquarters Hospital Perambalur", "Perambalur", 11.23, 78.88, f_class="general_hospital", f_type="district", is_major=True),
    ]
    report = check_major_hospital_completeness(
        merged,
        districts=["Salem", "Perambalur", "Erode"],
        wikidata_candidates=wiki,
    )
    assert report.expected_count == 4
    assert report.matched_count == 2  # Salem matched + Perambalur recovered from Wikidata
    assert len(report.recovered_from_wikidata) == 1
    assert len(report.missing) == 2
    assert all(m.district == "Erode" for m in report.missing)

    csv_path = write_missing_major_hospitals_csv(report.missing, tmp_path / "missing_major_hospitals.csv")
    assert csv_path.exists()
    content = csv_path.read_text(encoding="utf-8")
    assert "Erode" in content


def test_emergency_nearest_under_300ms_and_directory_pagination_filters(
    test_settings: Settings,
) -> None:
    app = create_app(test_settings, llm_provider=None)
    Base.metadata.create_all(bind=app.state.engine)

    now = datetime.now(timezone.utc)
    # Build 3,000 facilities across all 20 districts
    records: list[FacilityRecord] = []
    districts = test_settings.facility_districts
    assert len(districts) == 20

    for i in range(3000):
        dist = districts[i % len(districts)]
        is_major = (i // len(districts)) % 5 == 0
        f_class = "medical_college" if (i // len(districts)) % 15 == 0 else ("multispeciality_hospital" if is_major else "clinic")
        tier = "listed" if is_major else "mapped"
        records.append(
            FacilityRecord(
                id=f"fac_{i}",
                code=f"code_{i}",
                name=f"{'Major Hospital' if is_major else 'Clinic'} {i}",
                facility_type="medical_college" if f_class == "medical_college" else "private",
                facility_class=f_class,
                confidence_tier=tier,
                district=dist,
                phone="04422223333" if is_major else None,
                lat=11.0 + (i % 250) * 0.01,
                lon=77.0 + (i // 250) * 0.25,
                is_24x7=is_major,
                is_major=is_major,
                accepts_108=is_major,
                capabilities=frozenset({"emergency", "trauma", "icu"}) if is_major else frozenset({"opd_clinic"}),
                schemes_accepted=frozenset({"CMCHIS"}) if is_major else frozenset(),
                source_url="https://osm.org/test",
                last_verified=now,
            )
        )

    with TestClient(app) as client:
        app.state.facility_index = FacilityIndex(records)
        # 1. Configured 20 districts endpoint
        d_resp = client.get("/facilities/districts")
        assert d_resp.status_code == 200
        assert len(d_resp.json()) == 20
        assert "Coimbatore" in d_resp.json()

        # 2. Pagination + district + is_major filter
        dir_page1 = client.get(
            "/facilities/directory",
            params={"district": "Coimbatore", "is_major": "true", "limit": 5, "offset": 0},
        )
        assert dir_page1.status_code == 200
        p1 = dir_page1.json()
        assert p1["total"] > 5
        assert len(p1["facilities"]) == 5
        assert all(f["district"] == "Coimbatore" and f["is_major"] is True for f in p1["facilities"])

        dir_page2 = client.get(
            "/facilities/directory",
            params={"district": "Coimbatore", "is_major": "true", "limit": 5, "offset": 5},
        )
        assert dir_page2.status_code == 200
        assert dir_page2.json()["facilities"][0]["id"] != p1["facilities"][0]["id"]

        # 3. /emergency/nearest performance under 300ms on 3,000 facilities
        t0 = time.perf_counter()
        em_resp = client.get(
            "/emergency/nearest",
            params={"lat": 11.5, "lon": 78.0, "need": "trauma", "limit": 5},
        )
        wall_ms = (time.perf_counter() - t0) * 1000.0
        assert em_resp.status_code == 200
        em_data = em_resp.json()
        assert em_data["elapsed_ms"] < 300.0
        assert wall_ms < 300.0
        assert len(em_data["recommendations"]) >= 1
