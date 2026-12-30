"""Tests for real district facilities, collectors/dedupe, tier-gated RED recommendations, directory API, and admin verify."""

from datetime import datetime, timedelta, timezone
from pathlib import Path

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import Base
from app.core.security import Role, hash_password
from app.facilities.importer import (
    DEFAULT_DISTRICTS_CSV,
    import_facilities_csv,
    parse_facility_csv,
)
from app.facilities.index import FacilityRecord
from app.facilities.need_mapper import load_need_mapping, resolve_need
from app.facilities.recommender import recommend_facilities
from app.main import create_app
from app.models.auth import AuditLog, User
from app.models.facility import Facility
from app.triage.loader import load_ontology, load_rules
from app.triage.schemas import TriageLevel
from scripts.collect_facilities.merge_and_dedupe import merge_and_dedupe_facilities
from scripts.collect_facilities.osm_overpass import parse_overpass_elements
from scripts.collect_facilities.schema import RawFacilityCandidate, SourceRecord


def _candidate(
    name: str,
    *,
    lat: float,
    lon: float,
    district: str = "Chennai",
    address: str = "",
    facility_class: str = "general_hospital",
    open_24x7: bool = False,
    caps: list[str] | None = None,
    schemes: list[str] | None = None,
    official_list: bool = False,
    verified_by: str | None = None,
    verified_at: datetime | None = None,
    source_name: str = "OpenStreetMap (ODbL)",
    source_url: str = "https://www.openstreetmap.org/node/1",
) -> RawFacilityCandidate:
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    return RawFacilityCandidate(
        name=name,
        facility_class=facility_class,  # type: ignore[arg-type]
        facility_type="private",
        district=district,
        address=address,
        lat=lat,
        lon=lon,
        open_24x7=open_24x7,
        capabilities=caps or [],
        schemes_accepted=schemes or [],
        sources=[SourceRecord(name=source_name, url=source_url, retrieved_at="2026-12-01T00:00:00Z")],
        official_list_named_speciality=official_list,
        verified_by=verified_by,
        verified_at=verified_at,
        last_verified=now,
    )


def test_dedupe_merges_within_100m_and_flags_uncertain_pairs() -> None:
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    osm = _candidate(
        "Apollo Specialty Hospital",
        lat=13.0600,
        lon=80.2500,
        address="21 Greams Lane, Chennai",
        facility_class="clinic",
        open_24x7=False,
        caps=["emergency"],
        source_name="OpenStreetMap (ODbL)",
        source_url="https://www.openstreetmap.org/node/101",
    )
    cmchis = _candidate(
        "Apollo Speciality",
        lat=13.0604,  # ~45m away
        lon=80.2503,
        address="21 Greams Lane Chennai",
        facility_class="multispeciality_hospital",
        open_24x7=True,
        caps=["cardiology", "icu"],
        schemes=["CMCHIS"],
        official_list=True,
        source_name="CMCHIS Official List",
        source_url="https://www.cmchistn.com/",
    )
    uncertain_neighbor = _candidate(
        "Apollo Care",
        lat=13.0608,  # ~90m away, partial name overlap without matching address
        lon=80.2500,
        address="99 Anna Salai",
        facility_class="clinic",
        source_url="https://www.openstreetmap.org/node/102",
    )

    res = merge_and_dedupe_facilities([osm, cmchis, uncertain_neighbor], now=now)
    assert res.merged_duplicate_count == 1
    assert len(res.merged) == 2
    merged_apollo = next(m for m in res.merged if "Apollo" in m.name)
    assert merged_apollo.facility_class == "multispeciality_hospital"
    assert merged_apollo.confidence_tier == "listed"
    assert merged_apollo.open_24x7 is True
    assert set(merged_apollo.capabilities) == {"cardiology", "emergency", "icu"}
    assert merged_apollo.schemes_accepted == ["CMCHIS"]
    assert len(merged_apollo.sources) == 2
    assert len(res.uncertain_pairs) == 1


def test_strict_no_name_inference_and_strict_open_24x7_and_tier_rules() -> None:
    elements = [
        {
            "type": "node",
            "id": 9001,
            "lat": 13.0827,
            "lon": 80.2707,
            "tags": {
                "amenity": "hospital",
                "name": "Super Cardiac Trauma Maternity Children Hospital",
                # Intentionally omit opening_hours and healthcare:speciality
            },
        }
    ]
    cands = parse_overpass_elements(
        elements,
        fallback_district="Chennai",
        retrieved_at="2026-12-01T00:00:00Z",
    )
    assert len(cands) == 1
    cand = cands[0]
    assert cand.open_24x7 is False
    assert cand.capabilities == []

    stale_verified = _candidate(
        "Old Verified Hospital",
        lat=13.08,
        lon=80.27,
        caps=["emergency"],
        verified_by="admin1",
        verified_at=datetime(2026, 7, 1, tzinfo=timezone.utc),
    )
    fresh_verified = _candidate(
        "Fresh Verified Hospital",
        lat=13.10,
        lon=80.29,
        caps=["emergency"],
        verified_by="admin1",
        verified_at=datetime(2026, 11, 20, tzinfo=timezone.utc),
    )
    deduped = merge_and_dedupe_facilities(
        [cand, stale_verified, fresh_verified],
        now=datetime(2026, 12, 1, tzinfo=timezone.utc),
    )
    tiers = {m.name: m.confidence_tier for m in deduped.merged}
    assert tiers[cand.name] == "mapped"
    assert tiers["Old Verified Hospital"] == "mapped"
    assert tiers["Fresh Verified Hospital"] == "verified"


def test_every_rule_category_and_ontology_body_system_is_mapped() -> None:
    mapping = load_need_mapping()
    rules = load_rules()
    ontology = load_ontology()

    rule_categories = {r.category for r in rules}
    assert rule_categories.issubset(set(mapping.category_to_need.keys()))

    body_systems = {s.body_system for s in ontology.items if s.body_system}
    assert body_systems.issubset(set(mapping.body_system_to_need.keys()))

    cardiac_req = resolve_need(rule_categories=["chest_heart"], mapping=mapping)
    assert {"cardiology", "icu"}.issubset(cardiac_req.required_capabilities)


def test_red_never_returns_mapped_only_primary_and_surfaces_call_to_confirm() -> None:
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    mapped_near = FacilityRecord(
        id="f_mapped",
        code="f_mapped",
        name="Mapped Nearest 24x7 Hospital",
        facility_type="private",
        facility_class="multispeciality_hospital",
        confidence_tier="mapped",
        district="Chennai",
        address="10 Mount Road",
        pincode="600002",
        phone="+91-44-11111111",
        lat=13.0827,
        lon=80.2707,
        is_24x7=True,
        accepts_108=True,
        capabilities=frozenset({"emergency", "cardiology", "icu"}),
        schemes_accepted=frozenset(),
        sources=({"name": "OpenStreetMap (ODbL)", "url": "https://osm.org/1", "retrieved_at": "2026-12-01T00:00:00Z"},),
        source_url="https://osm.org/1",
        last_verified=now,
    )
    listed_farther = FacilityRecord(
        id="f_listed",
        code="f_listed",
        name="Listed Medical College",
        facility_type="medical_college",
        facility_class="medical_college",
        confidence_tier="listed",
        district="Chennai",
        address="Park Town",
        pincode="600003",
        phone="+91-44-22222222",
        lat=13.1100,
        lon=80.2900,
        is_24x7=True,
        accepts_108=True,
        capabilities=frozenset({"emergency", "cardiology", "icu"}),
        schemes_accepted=frozenset({"CMCHIS"}),
        sources=({"name": "CMCHIS", "url": "https://cmchistn.com", "retrieved_at": "2026-12-01T00:00:00Z"},),
        source_url="https://cmchistn.com",
        last_verified=now,
    )

    res = recommend_facilities(
        [mapped_near, listed_farther],
        level=TriageLevel.RED,
        need="cardiac",
        lat=13.0827,
        lon=80.2707,
        now=now,
    )
    assert res.fallback_used is False
    assert [r.id for r in res.recommendations] == ["f_listed"]
    assert res.recommendations[0].confidence_tier == "listed"
    assert res.recommendations[0].call_to_confirm is False
    assert [r.id for r in res.mapped_call_to_confirm] == ["f_mapped"]
    assert res.mapped_call_to_confirm[0].confidence_tier == "mapped"
    assert res.mapped_call_to_confirm[0].call_to_confirm is True

    # If ONLY mapped facilities exist, primary falls back to verified/listed 24x7 or surfaces empty with call-to-confirm
    res_mapped_only = recommend_facilities(
        [mapped_near],
        level=TriageLevel.RED,
        need="cardiac",
        lat=13.0827,
        lon=80.2707,
        now=now,
    )
    assert res_mapped_only.recommendations == []
    assert res_mapped_only.fallback_used is True
    assert res_mapped_only.fallback_message is not None
    assert [r.id for r in res_mapped_only.mapped_call_to_confirm] == ["f_mapped"]


def test_importer_rejects_missing_sources_and_imports_districts_csv_cleanly(
    tmp_path: Path, db_session: Session
) -> None:
    bad_csv = tmp_path / "missing_sources.csv"
    bad_csv.write_text(
        "name,type,facility_class,confidence_tier,lat,lon,district,address,pincode,phone,open_24x7,capabilities,schemes_accepted,sources_json,source_url,verified_by,verified_at,last_verified\n"
        'Test Clinic,PHC,clinic,mapped,13.08,80.27,Chennai,Anna Salai,600002,0441234,false,opd_clinic,,[],,,,2026-12-01T00:00:00Z\n',
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="sources"):
        parse_facility_csv(bad_csv)

    from app.core.config import get_settings

    rows = parse_facility_csv(DEFAULT_DISTRICTS_CSV)
    assert len(rows) > 0
    allowed_districts = set(get_settings().facility_districts)
    assert all(r.district in allowed_districts for r in rows)
    assert not any("SYNTHETIC" in r.name.upper() for r in rows)

    summary = import_facilities_csv(db_session, DEFAULT_DISTRICTS_CSV)
    assert summary.created == summary.total_rows == len(rows)
    assert db_session.query(Facility).count() == len(rows)


def test_directory_filters_and_admin_verify_endpoint(test_settings: Settings) -> None:
    app = create_app(test_settings, llm_provider=None)
    Base.metadata.create_all(bind=app.state.engine)
    now = datetime.now(timezone.utc)

    with app.state.session_factory() as db:
        admin = User(
            username="admin_fac",
            role=Role.ADMIN.value,
            password_hash=hash_password("admin-pass-1"),
            display_label="Admin User",
        )
        patient = User(
            username="patient_fac",
            role=Role.PATIENT.value,
            password_hash=hash_password("patient-pass-1"),
            display_label="Patient User",
        )
        db.add_all([admin, patient])
        db.commit()

        f1 = Facility(
            code="chn_mapped_clinic",
            name="Adyar Cardiac Clinic",
            facility_type="private",
            facility_class="multispeciality_hospital",
            confidence_tier="mapped",
            district="Chennai",
            address="Adyar, Chennai",
            pincode="600020",
            phone="+91-44-33333333",
            lat=13.0067,
            lon=80.2570,
            is_24x7=True,
            accepts_108=True,
            schemes_supported_json=["CMCHIS"],
            sources_json=[
                {"name": "OpenStreetMap (ODbL)", "url": "https://osm.org/55", "retrieved_at": "2026-12-01T00:00:00Z"}
            ],
            source_url="https://osm.org/55",
            last_verified=now - timedelta(days=5),
        )
        f2 = Facility(
            code="ran_phc",
            name="Ranipet Block PHC",
            facility_type="PHC",
            facility_class="phc",
            confidence_tier="listed",
            district="Ranipet",
            address="Ranipet Main Rd",
            pincode="632401",
            phone="+91-4172-222222",
            lat=12.9275,
            lon=79.3330,
            is_24x7=False,
            accepts_108=False,
            schemes_supported_json=["MRMBS"],
            sources_json=[
                {"name": "TN DPH", "url": "https://tnhealth.tn.gov.in/", "retrieved_at": "2026-12-01T00:00:00Z"}
            ],
            source_url="https://tnhealth.tn.gov.in/",
            last_verified=now - timedelta(days=2),
        )
        db.add_all([f1, f2])
        db.flush()
        from app.models.facility import FacilityCapability

        db.add_all(
            [
                FacilityCapability(facility_id=f1.id, capability_code="cardiology", available=True, last_verified=now),
                FacilityCapability(facility_id=f1.id, capability_code="emergency", available=True, last_verified=now),
                FacilityCapability(facility_id=f2.id, capability_code="opd_clinic", available=True, last_verified=now),
            ]
        )
        db.commit()
        f1_id = f1.id

    with TestClient(app) as client:
        dir_resp = client.get(
            "/facilities/directory",
            params={
                "district": "Chennai",
                "facility_class": "multispeciality_hospital",
                "speciality": "cardiology",
                "scheme": "CMCHIS",
                "is_24x7": "true",
            },
        )
        assert dir_resp.status_code == 200
        dbody = dir_resp.json()
        assert dbody["total"] == 1
        assert dbody["facilities"][0]["name"] == "Adyar Cardiac Clinic"
        assert dbody["facilities"][0]["confidence_tier"] == "mapped"

        patient_tok = client.post(
            "/auth/login", json={"username": "patient_fac", "password": "patient-pass-1"}
        ).json()["access_token"]
        forbidden = client.post(
            f"/admin/facilities/{f1_id}/verify",
            headers={"Authorization": f"Bearer {patient_tok}"},
        )
        assert forbidden.status_code == 403

        admin_tok = client.post(
            "/auth/login", json={"username": "admin_fac", "password": "admin-pass-1"}
        ).json()["access_token"]
        verify_resp = client.post(
            f"/admin/facilities/{f1_id}/verify",
            headers={"Authorization": f"Bearer {admin_tok}"},
        )
        assert verify_resp.status_code == 200, verify_resp.text
        vbody = verify_resp.json()
        assert vbody["confidence_tier"] == "verified"
        assert vbody["verified_by"] == "admin_fac"
        assert vbody["verified_at"] is not None
        assert set(vbody["capabilities"]) == {"cardiology", "emergency"}

        with app.state.session_factory() as db:
            logs = db.execute(
                select(AuditLog).where(AuditLog.action == "admin.facility_verified")
            ).scalars().all()
            assert len(logs) == 1
            assert f1_id in logs[0].payload_json


def test_trust_summary_reflects_clinician_registration_truthfully(test_settings: Settings) -> None:
    from app.models.triage import Rule

    app = create_app(test_settings, llm_provider=None)
    Base.metadata.create_all(bind=app.state.engine)

    with TestClient(app) as client:
        initial = client.get("/trust-summary")
        assert initial.status_code == 200
        ibody = initial.json()
        assert ibody["approved_rule_count"] == 0
        assert ibody["reviewers"] == []

        with app.state.session_factory() as db:
            doc = User(
                username="doc_tnmc",
                role=Role.CLINICIAN.value,
                password_hash=hash_password("doc-pass-1"),
                display_label="Dr. Ananya Rao",
                registration_number="TNMC-99881",
            )
            db.add(doc)
            db.flush()
            db.add(
                Rule(
                    rule_code="TEST_RED_01",
                    version=1,
                    status="approved",
                    severity="RED",
                    title="Synthetic Chest Pain Rule",
                    yaml_body="id: TEST_RED_01",
                    approved_by_user_id=doc.id,
                    approved_at=datetime.now(timezone.utc),
                )
            )
            db.commit()

        after = client.get("/trust-summary")
        assert after.status_code == 200
        abody = after.json()
        assert abody["approved_rule_count"] == 1
        assert abody["reviewers"] == [
            {"name": "Dr. Ananya Rao", "registration_number": "TNMC-99881"}
        ]
