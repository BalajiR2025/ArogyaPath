"""Tests for clinician sign-off workflow, review packet, trust summary, and coverage report."""

import csv
from io import StringIO
from pathlib import Path
import secrets

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.database import Base, create_db_engine, create_session_factory
from app.core.security import Role, hash_password
from app.main import create_app
from app.models.auth import User
from app.models.facility import Facility
from app.models.scheme import SchemeRule
from app.models.triage import Rule


RULE_TO_VERIFY = """id: SIGNOFF_TO_VERIFY_01
category: chest
when:
  age_group: any
  sex: any
  pregnant: null
  all_symptoms: []
  any_symptom: [chest_pain]
  duration: null
  severity: any
  escalate_if_high_risk: false
level: RED
message_en: "Chest pain requires urgent care."
message_ta:
  text: "நெஞ்சு வலிக்கு உடனடி மருத்துவ உதவி தேவை."
  review: needed
source: TO VERIFY
reviewed_by: null
status: draft
version: 1
"""

RULE_VERIFIED_SRC = """id: SIGNOFF_VERIFIED_02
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
message_en: "Shortness of breath needs clinic review."
message_ta:
  text: "மூச்சுத்திணறலுக்கு மருத்துவமனை பரிசோதனை தேவை."
  review: needed
source: WHO IMAI 2023
reviewed_by: null
status: in_review
version: 1
"""

RULE_EXTRA_03 = """id: SIGNOFF_VERIFIED_03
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
message_en: "Breathing difficulty requires emergency care."
message_ta:
  text: "மூச்சுத்திணறலுக்கு அவசர உதவி தேவை."
  review: needed
source: MoHFW STG 2024
reviewed_by: null
status: draft
version: 1
"""


def _build_env(tmp_path: Path):
    db_path = tmp_path / "signoff.db"
    settings = Settings(
        app_env="development",
        allow_password_login=True,
        database_url=f"sqlite:///{db_path}",
        jwt_secret=secrets.token_hex(32),
        allow_external_llm=False,
        llm_provider="off",
        seed_default_rules=False,
        seed_default_facilities=False,
        seed_default_schemes=False,
    )
    engine = create_db_engine(settings.database_url)
    Base.metadata.create_all(bind=engine)
    session_factory = create_session_factory(engine)

    with session_factory() as db:
        db.add_all(
            [
                User(
                    username="admin1",
                    role=Role.ADMIN.value,
                    password_hash=hash_password("admin-pass-1"),
                    display_label="Admin One",
                ),
                User(
                    username="clinician_verified",
                    role=Role.CLINICIAN.value,
                    password_hash=hash_password("clinician-pass-1"),
                    display_label="Dr. Meenakshi",
                    council="TNMC",
                    registration_number="TNMC-98765",
                    verified_by_admin=True,
                ),
                User(
                    username="clinician_unverified",
                    role=Role.CLINICIAN.value,
                    password_hash=hash_password("clinician-pass-2"),
                    display_label="Dr. Unverified",
                    council="TNMC",
                    registration_number="TNMC-00001",
                    verified_by_admin=False,
                ),
                Rule(
                    id="rule_to_verify",
                    rule_code="SIGNOFF_TO_VERIFY_01",
                    version=1,
                    title="Chest pain rule",
                    severity="RED",
                    yaml_body=RULE_TO_VERIFY,
                    status="in_review",
                ),
                Rule(
                    id="rule_verified_src",
                    rule_code="SIGNOFF_VERIFIED_02",
                    version=1,
                    title="Breathing rule",
                    severity="AMBER",
                    yaml_body=RULE_VERIFIED_SRC,
                    status="in_review",
                ),
                Rule(
                    id="rule_extra_03",
                    rule_code="SIGNOFF_VERIFIED_03",
                    version=1,
                    title="Extra breathing rule",
                    severity="RED",
                    yaml_body=RULE_EXTRA_03,
                    status="in_review",
                ),
            ]
        )
        db.commit()

    app = create_app(settings=settings)
    client = TestClient(app)
    return client, session_factory


def _login_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    token = resp.json()["access_token"]
    return {"Authorization": f"Bearer {token}"}


def test_only_verified_clinician_can_approve_rules(tmp_path: Path):
    client, _ = _build_env(tmp_path)
    admin_hdr = _login_headers(client, "admin1", "admin-pass-1")
    unver_hdr = _login_headers(client, "clinician_unverified", "clinician-pass-2")
    ver_hdr = _login_headers(client, "clinician_verified", "clinician-pass-1")

    # Admin cannot approve
    r1 = client.post("/admin/rules/rule_verified_src/approve", headers=admin_hdr)
    assert r1.status_code == 403

    # Unverified clinician cannot approve
    r2 = client.post(
        "/admin/rules/rule_verified_src/review-decision",
        headers=unver_hdr,
        json={"decision": "approve"},
    )
    assert r2.status_code == 403

    # Verified clinician can approve
    r3 = client.post(
        "/admin/rules/rule_verified_src/review-decision",
        headers=ver_hdr,
        json={"decision": "approve"},
    )
    assert r3.status_code == 200
    assert r3.json()["status"] == "approved"


def test_to_verify_source_blocks_approval_until_updated(tmp_path: Path):
    client, _ = _build_env(tmp_path)
    ver_hdr = _login_headers(client, "clinician_verified", "clinician-pass-1")

    # Direct approve blocked because source is TO VERIFY
    r1 = client.post("/admin/rules/rule_to_verify/approve", headers=ver_hdr)
    assert r1.status_code == 400
    assert "TO VERIFY" in r1.json()["detail"]

    # Bulk approve without entering source also blocked
    r2 = client.post(
        "/admin/rules/rule_to_verify/review-decision",
        headers=ver_hdr,
        json={"decision": "approve"},
    )
    assert r2.status_code == 400

    # Entering a verified source succeeds
    r3 = client.post(
        "/admin/rules/rule_to_verify/review-decision",
        headers=ver_hdr,
        json={"decision": "approve", "source": "ICMR Acute Chest Pain STG 2024"},
    )
    assert r3.status_code == 200
    assert r3.json()["status"] == "approved"
    assert "ICMR Acute Chest Pain STG 2024" in r3.json()["yaml_body"]


def test_bulk_review_flow_change_and_reject_require_comment_and_version(tmp_path: Path):
    client, _ = _build_env(tmp_path)
    ver_hdr = _login_headers(client, "clinician_verified", "clinician-pass-1")

    # Change without comment -> 400
    r1 = client.post(
        "/admin/rules/rule_verified_src/review-decision",
        headers=ver_hdr,
        json={"decision": "change"},
    )
    assert r1.status_code == 400

    # Reject without comment -> 400
    r2 = client.post(
        "/admin/rules/rule_verified_src/review-decision",
        headers=ver_hdr,
        json={"decision": "reject"},
    )
    assert r2.status_code == 400

    # Change with comment -> creates version 2 in_review
    r3 = client.post(
        "/admin/rules/rule_verified_src/review-decision",
        headers=ver_hdr,
        json={"decision": "change", "comment": "Clarify fever > 3 days"},
    )
    assert r3.status_code == 200
    assert r3.json()["version"] == 2
    assert r3.json()["status"] == "in_review"

    # Reject extra rule with comment -> retired
    r4 = client.post(
        "/admin/rules/rule_extra_03/review-decision",
        headers=ver_hdr,
        json={"decision": "reject", "comment": "Duplicate rule"},
    )
    assert r4.status_code == 200
    assert r4.json()["status"] == "retired"


def test_trust_summary_matches_db_counts(tmp_path: Path):
    client, _ = _build_env(tmp_path)
    ver_hdr = _login_headers(client, "clinician_verified", "clinician-pass-1")

    # Before any approval
    s0 = client.get("/trust-summary")
    assert s0.status_code == 200
    d0 = s0.json()
    assert d0["approved_rule_count"] == 0
    assert d0["total_rule_count"] == 3
    assert d0["reviewers"] == []

    # Approve 1 rule
    r = client.post("/admin/rules/rule_verified_src/approve", headers=ver_hdr)
    assert r.status_code == 200

    s1 = client.get("/trust-summary")
    assert s1.status_code == 200
    d1 = s1.json()
    assert d1["approved_rule_count"] == 1
    assert d1["total_rule_count"] == 3
    assert len(d1["reviewers"]) == 1
    assert d1["reviewers"][0]["name"] == "Dr. Meenakshi"
    assert d1["reviewers"][0]["registration_number"] == "TNMC-98765"


def test_review_packet_pdf_and_all_rules_csv_contain_every_rule(tmp_path: Path):
    client, _ = _build_env(tmp_path)
    ver_hdr = _login_headers(client, "clinician_verified", "clinician-pass-1")

    # Approve one rule so we have both draft and approved
    client.post("/admin/rules/rule_verified_src/approve", headers=ver_hdr)

    pdf_res = client.get("/admin/rules/review-packet.pdf?category=all", headers=ver_hdr)
    assert pdf_res.status_code == 200
    assert pdf_res.headers["content-type"].startswith("application/pdf")
    assert pdf_res.content[:4] == b"%PDF"
    assert len(pdf_res.content) > 1000

    csv_res = client.get("/admin/rules/export.csv?status=all", headers=ver_hdr)
    assert csv_res.status_code == 200
    rows = list(csv.DictReader(StringIO(csv_res.text)))
    codes = {row["rule_code"] for row in rows}
    assert {"SIGNOFF_TO_VERIFY_01", "SIGNOFF_VERIFIED_02", "SIGNOFF_VERIFIED_03"}.issubset(codes)


def test_coverage_report_accuracy_and_no_rounding_up(tmp_path: Path):
    client, session_factory = _build_env(tmp_path)
    admin_hdr = _login_headers(client, "admin1", "admin-pass-1")
    ver_hdr = _login_headers(client, "clinician_verified", "clinician-pass-1")

    # Approve 1 of 3 rules -> 33.3% (never 33.4% or 34%)
    client.post("/admin/rules/rule_verified_src/approve", headers=ver_hdr)

    with session_factory() as db:
        db.add_all(
            [
                Facility(
                    id="fac_1",
                    code="FAC_1",
                    name="Major Hospital 1",
                    district="Chennai",
                    facility_type="medical_college",
                    facility_class="medical_college",
                    is_major=True,
                    lat=13.08,
                    lon=80.27,
                    confidence_tier="verified",
                ),
                Facility(
                    id="fac_2",
                    code="FAC_2",
                    name="Major Hospital 2",
                    district="Chennai",
                    facility_type="general_hospital",
                    facility_class="general_hospital",
                    is_major=True,
                    lat=13.09,
                    lon=80.28,
                    confidence_tier="listed",
                ),
                Facility(
                    id="fac_3",
                    code="FAC_3",
                    name="Small Clinic",
                    district="Chennai",
                    facility_type="clinic",
                    facility_class="clinic",
                    is_major=False,
                    lat=13.10,
                    lon=80.29,
                    confidence_tier="mapped",
                ),
            ]
        )
        db.commit()

    cov = client.get("/admin/coverage-report", headers=admin_hdr)
    assert cov.status_code == 200
    data = cov.json()
    assert data["triage_rules"] == {"approved": 1, "total": 3, "percent": 33.3}
    assert data["scheme_rules"]["total"] >= 1
    assert data["major_hospitals"] == {"verified": 1, "total": 2, "percent": 50.0}
    assert data["all_facilities"] == {"verified": 1, "total": 3, "percent": 33.3}
