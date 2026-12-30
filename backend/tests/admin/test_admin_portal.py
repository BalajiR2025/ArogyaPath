"""Tests for Task 8: Admin / Clinician portal, rule lifecycle, facilities, schemes, and audit."""

import csv
from datetime import datetime, timedelta, timezone
from io import StringIO
from pathlib import Path
import secrets

from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.core.database import Base, create_db_engine, create_session_factory
from app.core.security import Role, hash_password
from app.main import create_app
from app.models.auth import AuditLog, User
from app.models.facility import Facility, FacilityCapability
from app.models.scheme import SchemeChunk
from app.models.triage import Rule
from app.schemes.embeddings import HashingEmbeddingBackend


SYNTH_RULE_YAML_V1 = """id: SYNTH_RULE_01
category: breathing
when:
  age_group: any
  sex: any
  pregnant: null
  all_symptoms: []
  any_symptom: [shortness_of_breath]
  duration: null
  severity: any
  escalate_if_high_risk: false
level: AMBER
message_en: "Synthetic rule v1 for shortness of breath."
message_ta:
  text: "செயற்கை விதி v1"
  review: needed
source: SYNTHETIC-GUIDELINE-01
reviewed_by: null
status: draft
version: 1
"""

SYNTH_RULE_YAML_V2 = """id: SYNTH_RULE_01
category: breathing
when:
  age_group: any
  sex: any
  pregnant: null
  all_symptoms: []
  any_symptom: [shortness_of_breath]
  duration: null
  severity: any
  escalate_if_high_risk: false
level: RED
message_en: "Synthetic rule v2 upgraded to RED."
message_ta:
  text: "செயற்கை விதி v2"
  review: verified
source: SYNTHETIC-GUIDELINE-02
reviewed_by: clinician1
status: draft
version: 1
"""


def _seed_users(db: Session) -> dict[str, User]:
    """Create synthetic patient, ASHA, clinician, and admin accounts."""
    users = {
        "patient": User(
            username="patient1",
            role=Role.PATIENT.value,
            password_hash=hash_password("patient-pass-1"),
            display_label="Synthetic Patient",
        ),
        "asha": User(
            username="asha1",
            role=Role.ASHA.value,
            password_hash=hash_password("asha-pass-1"),
            display_label="Synthetic ASHA",
        ),
        "clinician": User(
            username="clinician1",
            role=Role.CLINICIAN.value,
            password_hash=hash_password("clinician-pass-1"),
            display_label="Dr. Synthetic Clinician",
            verified_by_admin=True,
        ),
        "admin": User(
            username="admin1",
            role=Role.ADMIN.value,
            password_hash=hash_password("admin-pass-1"),
            display_label="Synthetic Admin",
        ),
    }
    for u in users.values():
        db.add(u)
    db.commit()
    for u in users.values():
        db.refresh(u)
    return users


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    """Authenticate and return Authorization headers."""
    resp = client.post("/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def _grant_triage_consent(client: TestClient, headers: dict[str, str]) -> None:
    """Record triage navigation consent for the caller."""
    resp = client.post(
        "/consents",
        headers=headers,
        json={"purpose": "triage_navigation", "text_version": "v1", "granted": True},
    )
    assert resp.status_code == 201, resp.text


def test_role_permissions_across_admin_endpoints(
    client: TestClient, db_session: Session
) -> None:
    """Verify RBAC matrix: patient/asha blocked, admin cannot approve, clinician cannot edit drafts."""
    _seed_users(db_session)
    patient_hdrs = _login(client, "patient1", "patient-pass-1")
    asha_hdrs = _login(client, "asha1", "asha-pass-1")
    clinician_hdrs = _login(client, "clinician1", "clinician-pass-1")
    admin_hdrs = _login(client, "admin1", "admin-pass-1")

    # Unauthenticated -> 401
    assert client.get("/admin/rules").status_code == 401
    assert client.get("/admin/facilities").status_code == 401
    assert client.get("/admin/schemes/docs").status_code == 401
    assert client.get("/admin/audit").status_code == 401

    # Patient and ASHA blocked on every admin endpoint -> 403
    for hdrs in (patient_hdrs, asha_hdrs):
        assert client.get("/admin/rules", headers=hdrs).status_code == 403
        assert client.get("/admin/rules/export.csv", headers=hdrs).status_code == 403
        assert (
            client.put("/admin/rules", headers=hdrs, json={"yaml_body": SYNTH_RULE_YAML_V1}).status_code
            == 403
        )
        assert client.post("/admin/rules/fake-id/submit", headers=hdrs).status_code == 403
        assert client.post("/admin/rules/fake-id/approve", headers=hdrs).status_code == 403
        assert client.post("/admin/rules/fake-id/retire", headers=hdrs).status_code == 403
        assert (
            client.post(
                "/admin/rules/test",
                headers=hdrs,
                json={"yaml_body": SYNTH_RULE_YAML_V1, "text": "shortness of breath"},
            ).status_code
            == 403
        )
        assert client.get("/admin/facilities", headers=hdrs).status_code == 403
        assert client.get("/admin/schemes/docs", headers=hdrs).status_code == 403
        assert client.get("/admin/audit", headers=hdrs).status_code == 403
        assert client.get("/admin/audit/verify", headers=hdrs).status_code == 403

    # Clinician cannot edit drafts; admin creates draft, then admin cannot approve
    assert (
        client.put("/admin/rules", headers=clinician_hdrs, json={"yaml_body": SYNTH_RULE_YAML_V1}).status_code
        == 403
    )
    created = client.put(
        "/admin/rules", headers=admin_hdrs, json={"yaml_body": SYNTH_RULE_YAML_V1}
    )
    assert created.status_code == 201, created.text
    rule_id = created.json()["id"]

    submitted = client.post(f"/admin/rules/{rule_id}/submit", headers=admin_hdrs)
    assert submitted.status_code == 200
    assert submitted.json()["status"] == "in_review"

    assert client.post(f"/admin/rules/{rule_id}/approve", headers=admin_hdrs).status_code == 403
    assert client.get("/admin/audit-log/verify", headers=clinician_hdrs).status_code == 403
    assert client.get("/admin/audit/verify", headers=clinician_hdrs).status_code == 200


def test_rule_lifecycle_version_diff_dry_run_and_csv_export(
    client: TestClient, db_session: Session
) -> None:
    """Edits append new versions, diff works, dry-run works, clinician approves, and CSV exports."""
    _seed_users(db_session)
    admin_hdrs = _login(client, "admin1", "admin-pass-1")
    clinician_hdrs = _login(client, "clinician1", "clinician-pass-1")

    # Invalid YAML / unknown ontology symptom IDs rejected with 422
    bad_syntax = client.put(
        "/admin/rules", headers=admin_hdrs, json={"yaml_body": "id: [unclosed"}
    )
    assert bad_syntax.status_code == 422
    bad_symptom = SYNTH_RULE_YAML_V1.replace("shortness_of_breath", "nonexistent_symptom_xyz")
    assert (
        client.put("/admin/rules", headers=admin_hdrs, json={"yaml_body": bad_symptom}).status_code
        == 422
    )

    # Dry-run test box
    test_ok = client.post(
        "/admin/rules/test",
        headers=admin_hdrs,
        json={"yaml_body": SYNTH_RULE_YAML_V2, "text": "Patient has shortness of breath"},
    )
    assert test_ok.status_code == 200
    body_ok = test_ok.json()
    assert body_ok["valid"] is True
    assert body_ok["fired"] is True
    assert body_ok["level"] == "RED"
    assert "shortness_of_breath" in body_ok["matched_symptoms"]

    test_bad = client.post(
        "/admin/rules/test",
        headers=admin_hdrs,
        json={"yaml_body": bad_symptom, "text": "shortness of breath"},
    )
    assert test_bad.status_code == 200
    assert test_bad.json()["valid"] is False

    # Create v1 draft, then v2 draft via PUT /admin/rules/{rule_code}
    r1 = client.put("/admin/rules", headers=admin_hdrs, json={"yaml_body": SYNTH_RULE_YAML_V1})
    assert r1.status_code == 201
    v1_id = r1.json()["id"]
    assert r1.json()["version"] == 1
    assert r1.json()["status"] == "draft"

    r2 = client.put(
        "/admin/rules/SYNTH_RULE_01",
        headers=admin_hdrs,
        json={"rule_code": "SYNTH_RULE_01", "yaml_body": SYNTH_RULE_YAML_V2},
    )
    assert r2.status_code == 201
    v2_id = r2.json()["id"]
    assert r2.json()["version"] == 2
    assert r2.json()["status"] == "draft"

    # v1 was never overwritten
    versions_resp = client.get("/admin/rules/SYNTH_RULE_01/versions", headers=admin_hdrs)
    assert versions_resp.status_code == 200
    diff_data = versions_resp.json()
    assert [v["version"] for v in diff_data["versions"]] == [2, 1]
    assert diff_data["diff_from_version"] == 1
    assert diff_data["diff_to_version"] == 2
    assert "-level: AMBER" in diff_data["unified_diff"]
    assert "+level: RED" in diff_data["unified_diff"]

    # Must submit before approve (draft -> approve returns 409)
    assert client.post(f"/admin/rules/{v2_id}/approve", headers=clinician_hdrs).status_code == 409
    assert client.post(f"/admin/rules/{v2_id}/submit", headers=admin_hdrs).status_code == 200

    approved = client.post(f"/admin/rules/{v2_id}/approve", headers=clinician_hdrs)
    assert approved.status_code == 200
    app_data = approved.json()
    assert app_data["status"] == "approved"
    assert app_data["reviewer_username"] == "clinician1"
    assert app_data["approved_at"] is not None

    # Approving v3 automatically retires v2
    r3 = client.put(
        "/admin/rules/SYNTH_RULE_01",
        headers=admin_hdrs,
        json={"yaml_body": SYNTH_RULE_YAML_V2.replace("v2 upgraded", "v3 upgraded")},
    )
    assert r3.status_code == 201
    v3_id = r3.json()["id"]
    assert client.post(f"/admin/rules/{v3_id}/submit", headers=admin_hdrs).status_code == 200
    assert client.post(f"/admin/rules/{v3_id}/approve", headers=clinician_hdrs).status_code == 200

    versions_after = client.get("/admin/rules/SYNTH_RULE_01/versions", headers=clinician_hdrs).json()[
        "versions"
    ]
    by_ver = {v["version"]: v for v in versions_after}
    assert by_ver[1]["status"] == "draft"
    assert by_ver[2]["status"] == "retired"
    assert by_ver[3]["status"] == "approved"
    assert by_ver[1]["id"] == v1_id

    # CSV export includes only approved rules + reviewer & date
    csv_resp = client.get("/admin/rules/export.csv", headers=clinician_hdrs)
    assert csv_resp.status_code == 200
    rows = list(csv.DictReader(StringIO(csv_resp.text)))
    synth_rows = [row for row in rows if row["rule_code"] == "SYNTH_RULE_01"]
    assert len(synth_rows) == 1
    assert synth_rows[0]["version"] == "3"
    assert synth_rows[0]["reviewer"] == "clinician1"
    assert synth_rows[0]["approved_at"] != ""

    # Retire v3
    retire = client.post(f"/admin/rules/{v3_id}/retire", headers=admin_hdrs)
    assert retire.status_code == 200
    assert retire.json()["status"] == "retired"

    # Audit trail valid and logged every rule lifecycle event
    verify = client.get("/admin/audit/verify", headers=admin_hdrs)
    assert verify.status_code == 200
    assert verify.json()["valid"] is True
    actions = {
        entry["action"]
        for entry in client.get("/admin/audit", headers=admin_hdrs, params={"limit": 100}).json()
    }
    assert {
        "admin.rule_edited",
        "admin.rule_submitted",
        "admin.rule_approved",
        "admin.rule_retired",
    }.issubset(actions)


def test_production_mode_ignores_unapproved_rules_until_clinician_approves(
    tmp_path: Path,
) -> None:
    """Production ignores draft rules even if allow_draft_rules=True; approved rules fire in prod."""
    db_path = tmp_path / "prod_rules.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    engine = create_db_engine(db_url)
    Base.metadata.create_all(bind=engine)
    engine.dispose()

    prod_settings = Settings(
        database_url=db_url,
        environment="production",
        allow_draft_rules=True,
        jwt_secret=secrets.token_hex(32),
        llm_provider="none",
        reminder_scheduler_enabled=False,
        schemes_index_dir=str(tmp_path / "schemes_idx"),
    )
    dev_settings = Settings(
        database_url=db_url,
        environment="development",
        allow_draft_rules=True,
        jwt_secret=prod_settings.jwt_secret,
        llm_provider="none",
        reminder_scheduler_enabled=False,
        schemes_index_dir=str(tmp_path / "schemes_idx"),
    )

    session_factory = create_session_factory(create_db_engine(db_url))
    with session_factory() as db:
        _seed_users(db)

    # Create a unique draft rule via dev app (same DB)
    dev_app = create_app(dev_settings, llm_provider=None)
    with TestClient(dev_app) as dev_client:
        admin_hdrs = _login(dev_client, "admin1", "admin-pass-1")
        patient_hdrs = _login(dev_client, "patient1", "patient-pass-1")
        clinician_hdrs = _login(dev_client, "clinician1", "clinician-pass-1")
        _grant_triage_consent(dev_client, patient_hdrs)

        draft_yaml = SYNTH_RULE_YAML_V2.replace("SYNTH_RULE_01", "SYNTH_PROD_GATE_99")
        draft_res = dev_client.put(
            "/admin/rules", headers=admin_hdrs, json={"yaml_body": draft_yaml}
        )
        assert draft_res.status_code == 201
        draft_id = draft_res.json()["id"]
        # Submit to in_review (still unapproved)
        assert (
            dev_client.post(f"/admin/rules/{draft_id}/submit", headers=admin_hdrs).status_code
            == 200
        )

        # In development + allow_draft_rules=True, unapproved rule fires & draft_rules_used=True
        dev_triage = dev_client.post(
            "/triage/start",
            headers=patient_hdrs,
            json={"text": "Patient has shortness of breath", "language": "en"},
        )
        assert dev_triage.status_code == 201, dev_triage.text
        dev_body = dev_triage.json()
        assert dev_body["draft_rules_used"] is True
        assert "SYNTH_PROD_GATE_99" in [h["rule_id"] for h in dev_body["rule_hits"]]

    # In production, even with allow_draft_rules=True env flag, unapproved rule is ignored
    prod_app = create_app(prod_settings, llm_provider=None)
    with TestClient(prod_app) as prod_client:
        # Password login is refused in production; reuse JWTs signed with the shared secret
        assert (
            prod_client.post(
                "/auth/login", json={"username": "patient1", "password": "patient-pass-1"}
            ).status_code
            == 403
        )

        prod_triage_before = prod_client.post(
            "/triage/start",
            headers=patient_hdrs,
            json={"text": "Patient has shortness of breath", "language": "en"},
        )
        assert prod_triage_before.status_code == 201, prod_triage_before.text
        before_body = prod_triage_before.json()
        assert before_body["draft_rules_used"] is False
        assert "SYNTH_PROD_GATE_99" not in [h["rule_id"] for h in before_body["rule_hits"]]

        # Clinician approves the rule -> now production fires it with draft_rules_used=False
        assert (
            prod_client.post(
                f"/admin/rules/{draft_id}/approve", headers=clinician_hdrs
            ).status_code
            == 200
        )

        prod_triage_after = prod_client.post(
            "/triage/start",
            headers=patient_hdrs,
            json={"text": "Patient has shortness of breath", "language": "en"},
        )
        assert prod_triage_after.status_code == 201, prod_triage_after.text
        after_body = prod_triage_after.json()
        assert after_body["draft_rules_used"] is False
        assert "SYNTH_PROD_GATE_99" in [h["rule_id"] for h in after_body["rule_hits"]]


def test_facility_admin_freshness_hospital_self_report_and_recommend(
    client: TestClient, db_session: Session
) -> None:
    """Admin facility edits update freshness & caps; signed hospital link updates /recommend."""
    _seed_users(db_session)
    now = datetime.now(timezone.utc)
    f_green = Facility(
        code="SYNTH-PHC-1",
        name="Synthetic Green PHC",
        facility_type="PHC",
        district="Madurai",
        phone="0452-2000001",
        lat=9.9252,
        lon=78.1198,
        is_24x7=False,
        accepts_108=False,
        schemes_supported_json=["CMCHIS"],
        last_verified=now - timedelta(days=5),
    )
    f_amber = Facility(
        code="SYNTH-CHC-2",
        name="Synthetic Amber CHC",
        facility_type="CHC",
        district="Madurai",
        phone="0452-2000002",
        lat=9.9300,
        lon=78.1200,
        is_24x7=False,
        accepts_108=False,
        last_verified=now - timedelta(days=60),
    )
    f_red = Facility(
        code="SYNTH-DH-3",
        name="Synthetic Red District Hospital",
        facility_type="district",
        confidence_tier="listed",
        district="Madurai",
        phone="0452-2000003",
        lat=9.9350,
        lon=78.1250,
        is_24x7=False,
        accepts_108=False,
        last_verified=now - timedelta(days=120),
    )
    db_session.add_all([f_green, f_amber, f_red])
    db_session.flush()
    db_session.add(
        FacilityCapability(facility_id=f_red.id, capability_code="emergency", available=True)
    )
    db_session.commit()

    admin_hdrs = _login(client, "admin1", "admin-pass-1")
    listing = client.get("/admin/facilities", headers=admin_hdrs)
    assert listing.status_code == 200
    by_code = {f["code"]: f for f in listing.json()}
    assert by_code["SYNTH-PHC-1"]["freshness_color"] == "green"
    assert by_code["SYNTH-CHC-2"]["freshness_color"] == "amber"
    assert by_code["SYNTH-DH-3"]["freshness_color"] == "red"

    # Admin verifies & updates red facility -> becomes green + capabilities updated
    upd = client.put(
        f"/admin/facilities/{f_red.id}",
        headers=admin_hdrs,
        json={
            "phone": "0452-2999999",
            "is_24x7": True,
            "capabilities": ["emergency", "icu", "ambulance"],
        },
    )
    assert upd.status_code == 200, upd.text
    upd_data = upd.json()
    assert upd_data["freshness_color"] == "green"
    assert upd_data["phone"] == "0452-2999999"
    assert set(upd_data["capabilities"]) == {"emergency", "icu", "ambulance"}

    # Issue signed hospital self-report token
    tok_resp = client.post(
        f"/admin/facilities/{f_red.id}/hospital-token", headers=admin_hdrs
    )
    assert tok_resp.status_code == 200
    token = tok_resp.json()["token"]
    assert "/hospital-update?token=" in tok_resp.json()["public_url"]

    # Tampered token rejected
    assert client.get(f"/facilities/hospital-update/{token}tampered").status_code == 401

    # Public hospital GET + POST (no Bearer auth)
    pub_get = client.get(f"/facilities/hospital-update/{token}")
    assert pub_get.status_code == 200
    assert pub_get.json()["facility_id"] == f_red.id

    pub_post = client.post(
        f"/facilities/hospital-update/{token}",
        json={"is_24x7": True, "bed_availability_note": "6 ICU beds ready"},
    )
    assert pub_post.status_code == 200
    assert pub_post.json()["hospital_note"] == "6 ICU beds ready"
    assert pub_post.json()["hospital_reported_at"] is not None

    # Surfaced in /facilities/recommend
    rec = client.get(
        "/facilities/recommend",
        params={"level": "RED", "need": "general", "lat": 9.935, "lon": 78.125},
    )
    assert rec.status_code == 200, rec.text
    recs = rec.json()["recommendations"]
    assert len(recs) >= 1
    matched = [r for r in recs if r["id"] == f_red.id]
    assert len(matched) == 1
    assert matched[0]["hospital_reported_note"] == "6 ICU beds ready"
    assert matched[0]["hospital_reported_at"] is not None

    # Audit log captures both admin update and hospital self-report
    audits = client.get("/admin/audit", headers=admin_hdrs).json()
    actions = {a["action"] for a in audits}
    assert {"admin.facility_updated", "admin.hospital_token_issued", "facility.hospital_reported"}.issubset(
        actions
    )


def test_scheme_doc_upload_rebuilds_index_and_audits(
    client: TestClient, db_session: Session, tmp_path: Path
) -> None:
    """Uploading an official scheme document indexes chunks, writes manifest, and audits."""
    _seed_users(db_session)
    admin_hdrs = _login(client, "admin1", "admin-pass-1")

    corpus_dir = tmp_path / "scheme_corpus"
    corpus_dir.mkdir(parents=True, exist_ok=True)
    index_dir = tmp_path / "scheme_index"
    client.app.state.scheme_corpus_dir = corpus_dir  # type: ignore[union-attr]
    client.app.state.settings = client.app.state.settings.model_copy(  # type: ignore[union-attr]
        update={"schemes_index_dir": str(index_dir)}
    )
    client.app.state.scheme_embedding_backend = HashingEmbeddingBackend(dimension=256)  # type: ignore[union-attr]

    # Unsupported extension rejected
    bad_ext = client.post(
        "/admin/schemes/docs",
        headers=admin_hdrs,
        files={"file": ("malware.exe", b"MZ...", "application/octet-stream")},
        data={
            "scheme_code": "CMCHIS",
            "doc_title": "Invalid doc",
            "source_url": "https://cmchis.example.invalid/bad.exe",
        },
    )
    assert bad_ext.status_code == 422

    sample_text = (
        "# CMCHIS Cardiac Coverage\n\n"
        "Eligible families with valid ration card receive cashless emergency cardiac care.\n"
    ).encode("utf-8")
    up = client.post(
        "/admin/schemes/docs",
        headers=admin_hdrs,
        files={"file": ("cmchis_cardiac_note.txt", sample_text, "text/plain")},
        data={
            "scheme_code": "CMCHIS",
            "scheme_name": "CMCHIS Synthetic",
            "doc_title": "CMCHIS Cardiac Note",
            "source_url": "https://cmchis.example.invalid/cardiac-note.txt",
            "language": "en",
            "last_verified": "2026-04-01T00:00:00Z",
        },
    )
    assert up.status_code == 201, up.text
    up_data = up.json()
    assert up_data["scheme_code"] == "cmchis"
    assert up_data["chunk_count"] >= 1
    assert up_data["source_url"] == "https://cmchis.example.invalid/cardiac-note.txt"

    docs_list = client.get("/admin/schemes/docs", headers=admin_hdrs)
    assert docs_list.status_code == 200
    assert any(d["doc_title"] == "CMCHIS Cardiac Note" for d in docs_list.json())

    chunks = db_session.execute(
        select(SchemeChunk).where(
            SchemeChunk.source_url == "https://cmchis.example.invalid/cardiac-note.txt"
        )
    ).scalars().all()
    assert len(chunks) >= 1
    assert (corpus_dir / "manifest.yaml").exists()

    index_dir = Path(client.app.state.settings.schemes_index_dir)  # type: ignore[union-attr]
    assert (index_dir / "schemes.faiss").exists()

    audits = client.get(
        "/admin/audit", headers=admin_hdrs, params={"action": "admin.scheme_doc_uploaded"}
    ).json()
    assert len(audits) == 1


def test_filtered_audit_query_and_hash_chain_verification(
    client: TestClient, db_session: Session
) -> None:
    """Audit endpoint filters by actor, action, rule_id, case_id, date_from, and verifies chain."""
    users = _seed_users(db_session)
    admin_hdrs = _login(client, "admin1", "admin-pass-1")

    repo = AuditRepository(db_session)
    repo.log(
        actor=users["admin"].id,
        actor_role="admin",
        action="triage.evaluated",
        payload={"case_id": "case-filter-101", "rule_ids": ["SYNTH_RULE_A"]},
    )
    repo.log(
        actor=users["clinician"].id,
        actor_role="clinician",
        action="clinician.rule_approved",
        payload={"case_id": "case-filter-202", "rule_code": "SYNTH_RULE_B"},
        commit=True,
    )

    by_case = client.get(
        "/admin/audit", headers=admin_hdrs, params={"case_id": "case-filter-101"}
    ).json()
    assert len(by_case) == 1
    assert by_case[0]["actor_id"] == users["admin"].id

    by_rule = client.get(
        "/admin/audit", headers=admin_hdrs, params={"rule_id": "SYNTH_RULE_B"}
    ).json()
    assert len(by_rule) == 1
    assert by_rule[0]["actor_id"] == users["clinician"].id

    by_actor = client.get(
        "/admin/audit", headers=admin_hdrs, params={"actor": users["clinician"].id}
    ).json()
    assert all(row["actor_id"] == users["clinician"].id for row in by_actor)
    assert len(by_actor) >= 1

    future_from = (datetime.now(timezone.utc) + timedelta(days=2)).strftime("%Y-%m-%d")
    empty_future = client.get(
        "/admin/audit", headers=admin_hdrs, params={"date_from": future_from}
    ).json()
    assert empty_future == []

    verify = client.get("/admin/audit/verify", headers=admin_hdrs)
    assert verify.status_code == 200
    assert verify.json()["valid"] is True
    assert verify.json()["checked_count"] >= 2
