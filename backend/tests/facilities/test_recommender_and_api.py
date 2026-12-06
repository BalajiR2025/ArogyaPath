"""Tests for facility recommender, staleness, fallback, baseline, and <300ms API latency."""

from datetime import datetime, timedelta, timezone
from pathlib import Path
import time

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.database import Base
from app.facilities.importer import import_facilities_csv

SYNTHETIC_FIXTURE_CSV = (
    Path(__file__).resolve().parents[1] / "fixtures" / "synthetic_facilities_fixture.csv"
)
from app.facilities.index import FacilityRecord
from app.facilities.recommender import (
    is_last_verified_stale,
    nearest_first,
    recommend_facilities,
)
from app.main import create_app
from app.triage.schemas import TriageLevel


def _rec(
    fid: str,
    *,
    name: str,
    lat: float,
    lon: float,
    is_24x7: bool = True,
    caps: set[str] | None = None,
    schemes: set[str] | None = None,
    days_old: int = 5,
) -> FacilityRecord:
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    return FacilityRecord(
        id=fid,
        code=fid,
        name=name,
        facility_type="CHC",
        district="Tiruchirappalli",
        phone="+91-0000000000",
        lat=lat,
        lon=lon,
        is_24x7=is_24x7,
        accepts_108=is_24x7,
        capabilities=frozenset(caps or {"emergency"}),
        schemes_accepted=frozenset(schemes or set()),
        source_url="https://example.invalid/fac",
        last_verified=now - timedelta(days=days_old),
    )


def test_capability_filter_and_red_24x7_enforcement() -> None:
    records = [
        _rec("f_close_day_only", name="Day Clinic", lat=11.100, lon=78.600, is_24x7=False, caps={"emergency", "maternity", "cemonc"}),
        _rec("f_close_no_cemonc", name="PHC No CEmONC", lat=11.101, lon=78.601, is_24x7=True, caps={"emergency", "maternity"}),
        _rec("f_valid_farther", name="24x7 CEmONC", lat=11.150, lon=78.650, is_24x7=True, caps={"emergency", "maternity", "cemonc"}),
    ]

    res = recommend_facilities(
        records,
        level=TriageLevel.RED,
        need="maternity",
        lat=11.100,
        lon=78.600,
    )
    assert res.fallback_used is False
    assert [r.id for r in res.recommendations] == ["f_valid_farther"]
    assert all(r.is_24x7 for r in res.recommendations)
    assert all({"maternity", "cemonc"}.issubset(r.capabilities) for r in res.recommendations)


def test_scheme_tie_breaker_and_staleness_flag() -> None:
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    records = [
        _rec("f_no_scheme", name="A Hospital", lat=11.120, lon=78.620, caps={"emergency", "trauma"}, schemes=set(), days_old=120),
        _rec("f_with_scheme", name="B Hospital", lat=11.120, lon=78.620, caps={"emergency", "trauma"}, schemes={"CMCHIS"}, days_old=10),
    ]
    res = recommend_facilities(
        records,
        level=TriageLevel.AMBER,
        need="trauma",
        lat=11.100,
        lon=78.600,
        scheme="CMCHIS",
        stale_days=90,
        now=now,
    )
    assert [r.id for r in res.recommendations] == ["f_with_scheme", "f_no_scheme"]
    assert res.recommendations[0].scheme_matched is True
    assert res.recommendations[0].is_stale is False
    assert res.recommendations[1].is_stale is True
    assert is_last_verified_stale(records[0].last_verified, stale_days=90, now=now) is True


def test_fallback_message_when_nothing_matches_within_60km() -> None:
    records = [
        _rec("f_nearest_24x7", name="Nearest 24x7 Emergency", lat=11.110, lon=78.610, is_24x7=True, caps={"emergency"}),
        _rec("f_day_trauma", name="Day Trauma", lat=11.105, lon=78.605, is_24x7=False, caps={"emergency", "trauma"}),
        _rec("f_too_far", name="Far Trauma 24x7", lat=13.0827, lon=80.2707, is_24x7=True, caps={"emergency", "trauma"}),
    ]
    res = recommend_facilities(
        records,
        level=TriageLevel.RED,
        need="trauma",
        lat=11.100,
        lon=78.600,
        max_radius_km=60.0,
    )
    assert res.fallback_used is True
    assert res.fallback_message is not None
    assert "could not be matched" in res.fallback_message.lower()
    # RED fallback still enforces 24x7 + emergency
    assert [r.id for r in res.recommendations] == ["f_nearest_24x7"]
    assert res.recommendations[0].capability_matched is False
    assert res.recommendations[0].is_24x7 is True


def test_nearest_first_baseline_ignores_capability_and_24x7() -> None:
    records = [
        _rec("f_closest_day", name="Closest Day", lat=11.101, lon=78.601, is_24x7=False, caps={"emergency"}),
        _rec("f_farther_24x7", name="Farther 24x7", lat=11.200, lon=78.700, is_24x7=True, caps={"emergency", "trauma"}),
    ]
    baseline = nearest_first(records, lat=11.100, lon=78.600, limit=2)
    assert [r.id for r in baseline] == ["f_closest_day", "f_farther_24x7"]


def test_facilities_api_and_emergency_nearest_under_300ms(test_settings: Settings) -> None:
    app = create_app(test_settings, llm_provider=None)
    Base.metadata.create_all(bind=app.state.engine)
    with app.state.session_factory() as db:
        import_facilities_csv(db, SYNTHETIC_FIXTURE_CSV)

    with TestClient(app) as client:
        rec_resp = client.get(
            "/facilities/recommend",
            params={"level": "RED", "need": "maternity", "lat": 11.12, "lon": 78.65, "scheme": "CMCHIS"},
        )
        assert rec_resp.status_code == 200
        body = rec_resp.json()
        assert body["fallback_used"] is False
        assert len(body["recommendations"]) >= 1
        top = body["recommendations"][0]
        assert top["is_24x7"] is True
        assert {"maternity", "cemonc"}.issubset(top["capabilities"])
        assert top["reason"]

        detail_resp = client.get(f"/facilities/{top['id']}")
        assert detail_resp.status_code == 200
        assert detail_resp.json()["id"] == top["id"]

        assert client.get("/facilities/nonexistent-id").status_code == 404

        # Populate 500 synthetic records in memory and verify /emergency/nearest < 300ms
        bulk = [
            _rec(
                f"bulk_{i}",
                name=f"SYNTHETIC Facility {i}",
                lat=11.0 + (i % 50) * 0.01,
                lon=78.5 + (i // 50) * 0.01,
                is_24x7=(i % 2 == 0),
                caps={"emergency", "trauma"} if i % 3 == 0 else {"emergency"},
            )
            for i in range(500)
        ]
        app.state.facility_index.replace(bulk)

        t0 = time.perf_counter()
        emg_resp = client.get("/emergency/nearest", params={"lat": 11.12, "lon": 78.65})
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        assert emg_resp.status_code == 200
        emg_body = emg_resp.json()
        assert len(emg_body["recommendations"]) == 5
        assert all(r["is_24x7"] for r in emg_body["recommendations"])
        assert elapsed_ms < 300.0
        assert emg_body["elapsed_ms"] < 300.0
