"""Tests for staff allowlist CRUD, Google auth policy, verified clinician gate, /clinician, and /asha."""

from datetime import datetime, timezone
from pathlib import Path
import sys
import tempfile

from fastapi import HTTPException, status
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.core.database import Base
from app.core.security import Role, hash_password
from app.main import create_app
from app.models.auth import AuditLog, RoleAllowlist, User
from app.models.household import Household, Member
from app.models.pathway import Reminder
from app.models.triage import Case, Rule, TriageSession

REPO_ROOT = Path(__file__).resolve().parents[3]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))


def _make_user(
    db: Session,
    *,
    username: str,
    role: Role,
    password: str,
    email: str | None = None,
    verified_by_admin: bool = False,
) -> User:
    user = User(
        username=username,
        email=email,
        role=role.value,
        password_hash=hash_password(password),
        display_label=username,
        verified_by_admin=verified_by_admin,
        is_active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _login(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_google_login_allowlist_and_password_policy(tmp_path: Path) -> None:
    """Mocked Google verifier checks audience/expiry/email_verified; roles come only from allowlist."""
    db_url = f"sqlite:///{(tmp_path / 'google_auth.db').as_posix()}"
    settings = Settings(
        environment="development",
        database_url=db_url,
        jwt_secret="test-secret-google-allowlist-12345",
        allow_password_login=True,
        google_client_id="client-id-expected.apps.googleusercontent.com",
        bootstrap_admin_email="owner@arogyapath.org",
        retention_purge_enabled=False,
        reminder_scheduler_enabled=False,
    )
    app = create_app(settings, llm_provider=None)
    Base.metadata.create_all(bind=app.state.engine)

    def fake_verifier(token: str, audience: str) -> dict[str, object]:
        assert audience == settings.google_client_id
        if token == "bad_aud":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Wrong audience")
        if token == "expired":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Expired token")
        if token == "unverified":
            raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unverified email")
        if token == "bootstrap_admin":
            return {
                "iss": "https://accounts.google.com",
                "sub": "sub_admin",
                "email": "owner@arogyapath.org",
                "email_verified": True,
                "name": "Bootstrap Owner",
            }
        if token == "patient_user":
            return {
                "iss": "https://accounts.google.com",
                "sub": "sub_pat",
                "email": "visitor@example.com",
                "email_verified": True,
                "name": "Visitor",
                # Attempted role spoofing from token must be ignored
                "role": "admin",
            }
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Unknown token")

    app.state.google_token_verifier = fake_verifier

    with TestClient(app) as client:
        assert client.post("/auth/google", json={"id_token": "bad_aud"}).status_code == 401
        assert client.post("/auth/google", json={"id_token": "expired"}).status_code == 401
        assert client.post("/auth/google", json={"id_token": "unverified"}).status_code == 401

        pat = client.post("/auth/google", json={"id_token": "patient_user"})
        assert pat.status_code == 200
        assert pat.json()["role"] == "patient"
        pat_hdrs = {"Authorization": f"Bearer {pat.json()['access_token']}"}
        assert client.get("/admin/staff", headers=pat_hdrs).status_code == 403
        assert client.get("/clinician/cases", headers=pat_hdrs).status_code == 403

        adm = client.post("/auth/google", json={"id_token": "bootstrap_admin"})
        assert adm.status_code == 200
        assert adm.json()["role"] == "admin"
        adm_hdrs = {"Authorization": f"Bearer {adm.json()['access_token']}"}
        assert client.get("/admin/staff", headers=adm_hdrs).status_code == 200

    # Password login refused in production even if allow_password_login=True
    prod_db_url = f"sqlite:///{(tmp_path / 'prod_auth.db').as_posix()}"
    prod_settings = Settings(
        environment="production",
        database_url=prod_db_url,
        jwt_secret="test-secret-prod-12345",
        allow_password_login=True,
        retention_purge_enabled=False,
        reminder_scheduler_enabled=False,
    )
    prod_app = create_app(prod_settings, llm_provider=None)
    Base.metadata.create_all(bind=prod_app.state.engine)
    with TestClient(prod_app) as prod_client:
        assert prod_client.get("/auth/config").json()["password_login_enabled"] is False
        resp = prod_client.post("/auth/login", json={"username": "admin", "password": "pw"})
        assert resp.status_code == 403


def test_staff_crud_and_only_verified_clinician_can_approve_rules(
    client: TestClient, db_session: Session
) -> None:
    """Admin manages staff allowlist with audit logs; unverified clinician gets 403 on approve."""
    _make_user(db_session, username="admin_u", email="adm@ap.org", role=Role.ADMIN, password="pw1", verified_by_admin=True)
    _make_user(db_session, username="doc_u", email="doc@ap.org", role=Role.CLINICIAN, password="pw2", verified_by_admin=False)
    _make_user(db_session, username="asha_u", email="asha@ap.org", role=Role.ASHA, password="pw3")

    db_session.add(
        RoleAllowlist(email="adm@ap.org", role="admin", is_verified=True, is_active=True)
    )
    db_session.commit()

    admin_hdrs = _login(client, "admin_u", "pw1")
    doc_hdrs = _login(client, "doc_u", "pw2")
    asha_hdrs = _login(client, "asha_u", "pw3")

    # Role permissions
    assert client.get("/admin/staff", headers=doc_hdrs).status_code == 403
    assert client.get("/admin/staff", headers=asha_hdrs).status_code == 403

    # Admin adds unverified clinician
    created = client.post(
        "/admin/staff",
        headers=admin_hdrs,
        json={
            "email": "doc@ap.org",
            "role": "clinician",
            "full_name": "Dr. Test",
            "council": "TNMC",
            "registration_number": "TNMC-9999",
            "is_verified": False,
        },
    )
    assert created.status_code == 201, created.text
    staff_id = created.json()["id"]
    assert created.json()["is_verified"] is False

    # Create an in_review rule
    rule = Rule(
        rule_code="TEST_VER_01",
        version=1,
        status="in_review",
        severity="RED",
        title="Test verification gate",
        yaml_body="id: TEST_VER_01\n",
    )
    db_session.add(rule)
    db_session.commit()
    db_session.refresh(rule)

    # Unverified clinician CANNOT approve
    assert client.post(f"/admin/rules/{rule.id}/approve", headers=doc_hdrs).status_code == 403

    # Admin verifies clinician -> approval now succeeds
    verified = client.patch(
        f"/admin/staff/{staff_id}",
        headers=admin_hdrs,
        json={"is_verified": True},
    )
    assert verified.status_code == 200
    assert verified.json()["is_verified"] is True
    assert client.post(f"/admin/rules/{rule.id}/approve", headers=doc_hdrs).status_code == 200

    # Admin disables and removes staff
    assert client.patch(f"/admin/staff/{staff_id}", headers=admin_hdrs, json={"is_active": False}).status_code == 200
    assert client.delete(f"/admin/staff/{staff_id}", headers=admin_hdrs).status_code == 204

    actions = {
        a.action
        for a in db_session.execute(select(AuditLog)).scalars().all()
    }
    assert "admin.staff_added" in actions
    assert "admin.staff_verified" in actions
    assert "admin.staff_disabled" in actions
    assert "admin.staff_removed" in actions
    assert AuditRepository(db_session).verify_chain().valid is True


def test_clinician_case_review_blind_vignettes_and_eval_loader_export(
    client: TestClient, db_session: Session
) -> None:
    """Case review strips subject_id; vignette queue hides system/gold output; export validates."""
    _make_user(
        db_session,
        username="doc_rev",
        email="doc_rev@ap.org",
        role=Role.CLINICIAN,
        password="pw",
        verified_by_admin=True,
    )
    doc_hdrs = _login(client, "doc_rev", "pw")

    case = Case(subject_id="secret_patient_subj_99", language="en", current_triage_level="AMBER", status="open")
    db_session.add(case)
    db_session.flush()
    sess = TriageSession(
        case_id=case.id,
        subject_id="secret_patient_subj_99",
        raw_input="mild fever since yesterday",
        language="en",
        extracted_symptoms_json={"high_fever": "present"},
        final_level="AMBER",
        llm_status="disabled",
        extraction_complete=True,
        open_question_count=0,
    )
    db_session.add(sess)
    db_session.commit()
    db_session.refresh(sess)

    # Case review hides subject_id
    cases_resp = client.get("/clinician/cases", headers=doc_hdrs)
    assert cases_resp.status_code == 200
    assert "secret_patient_subj_99" not in cases_resp.text
    assert cases_resp.json()[0]["final_level"] == "AMBER"

    fb_resp = client.post(
        f"/clinician/cases/{sess.id}/feedback",
        headers=doc_hdrs,
        json={"judgment": "should_be_higher", "comment": "Elderly patient risk"},
    )
    assert fb_resp.status_code == 200
    assert fb_resp.json()["judgment"] == "should_be_higher"

    # Blind vignette labelling hides gold_level, labellers, category, hard_case_type
    vq_resp = client.get("/clinician/vignettes", headers=doc_hdrs)
    assert vq_resp.status_code == 200
    vq = vq_resp.json()
    assert vq["total_count"] > 0
    first = vq["items"][0]
    for hidden_key in ("gold_level", "labeller_1", "labeller_2", "category", "hard_case_type", "final_level"):
        assert hidden_key not in first

    lbl_resp = client.post(
        f"/clinician/vignettes/{first['id']}/label",
        headers=doc_hdrs,
        json={"chosen_level": "RED", "comment": "Clear red flag"},
    )
    assert lbl_resp.status_code == 200
    assert lbl_resp.json()["labelled_count"] == 1

    export_resp = client.get("/clinician/vignettes/export.csv", headers=doc_hdrs)
    assert export_resp.status_code == 200
    assert "text/csv" in export_resp.headers["content-type"]

    from evaluation.loaders import load_vignettes

    with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", encoding="utf-8", delete=False) as tf:
        tf.write(export_resp.text)
        tmp_path = Path(tf.name)
    try:
        loaded = load_vignettes(tmp_path)
        assert len(loaded) == 1
        assert loaded[0].id == first["id"]
        assert loaded[0].gold_level.value == "RED"
    finally:
        tmp_path.unlink(missing_ok=True)


def test_asha_household_isolation_and_dashboard_summary(
    client: TestClient, db_session: Session
) -> None:
    """ASHA worker sees only her own households, due-today reminders, and case summary."""
    asha1 = _make_user(db_session, username="asha_one", email="a1@ap.org", role=Role.ASHA, password="p1")
    asha2 = _make_user(db_session, username="asha_two", email="a2@ap.org", role=Role.ASHA, password="p2")

    hh1 = Household(household_code="HH-A1-01", asha_user_id=asha1.id, district="Chennai")
    hh2 = Household(household_code="HH-A2-01", asha_user_id=asha2.id, district="Chennai")
    db_session.add_all([hh1, hh2])
    db_session.flush()
    m1 = Member(household_id=hh1.id, pseudonym="M1", age_years=30, sex="f")
    db_session.add(m1)
    db_session.flush()
    c1 = Case(
        subject_id="subj_a1",
        member_id=m1.id,
        created_by_user_id=asha1.id,
        language="ta",
        current_triage_level="RED",
        status="open",
    )
    db_session.add(c1)
    db_session.flush()
    db_session.add(
        Reminder(
            case_id=c1.id,
            due_at=datetime.now(timezone.utc),
            channel="in_app",
            message="Check hospital arrival today",
            status="scheduled",
        )
    )
    db_session.commit()

    h1 = _login(client, "asha_one", "p1")
    dash = client.get("/asha/dashboard", headers=h1)
    assert dash.status_code == 200
    body = dash.json()
    assert [h["household_code"] for h in body["households"]] == ["HH-A1-01"]
    assert body["case_summary"]["total_cases"] == 1
    assert body["case_summary"]["red_cases"] == 1
    assert len(body["reminders_due_today"]) == 1
