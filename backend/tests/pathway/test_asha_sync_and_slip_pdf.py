"""Tests for ASHA isolation, idempotent offline sync, timeline API, and Tamil slip PDF."""

from io import BytesIO
import uuid

from fastapi.testclient import TestClient
from pypdf import PdfReader

from app.core.config import Settings
from app.core.database import Base
from app.core.security import Role, hash_password
from app.main import create_app
from app.models.auth import User
from app.models.household import Household, Member
from app.models.triage import Case, TriageSession


def _login_headers(client: TestClient, username: str, password: str) -> dict[str, str]:
    resp = client.post("/auth/login", json={"username": username, "password": password})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def test_asha_isolation_idempotent_sync_timeline_and_tamil_slip_pdf(
    test_settings: Settings,
) -> None:
    app = create_app(test_settings, llm_provider=None)
    Base.metadata.create_all(bind=app.state.engine)

    with app.state.session_factory() as db:
        db.add_all(
            [
                User(username="asha_a", role=Role.ASHA.value, password_hash=hash_password("pw-a")),
                User(username="asha_b", role=Role.ASHA.value, password_hash=hash_password("pw-b")),
            ]
        )
        db.commit()

    with TestClient(app) as client:
        h_a = _login_headers(client, "asha_a", "pw-a")
        h_b = _login_headers(client, "asha_b", "pw-b")

        # ASHA A creates household and member
        hh_a = client.post(
            "/households",
            headers=h_a,
            json={"household_code": "HH-SYNTH-A1", "district": "Tiruchirappalli"},
        )
        assert hh_a.status_code == 201
        hh_a_id = hh_a.json()["id"]

        # ASHA B creates own household
        hh_b = client.post(
            "/households",
            headers=h_b,
            json={"household_code": "HH-SYNTH-B1", "district": "Tiruchirappalli"},
        )
        assert hh_b.status_code == 201

        # ASHA A sees ONLY own household, ASHA B sees ONLY own household
        list_a = client.get("/households", headers=h_a).json()
        list_b = client.get("/households", headers=h_b).json()
        assert [h["household_code"] for h in list_a] == ["HH-SYNTH-A1"]
        assert [h["household_code"] for h in list_b] == ["HH-SYNTH-B1"]

        # ASHA B cannot add member to ASHA A's household
        forbidden = client.post(
            f"/households/{hh_a_id}/members",
            headers=h_b,
            json={"pseudonym": "Intruder", "age_years": 30, "sex": "f"},
        )
        assert forbidden.status_code == 403

        # Idempotent /sync/batch
        off_hh_id = str(uuid.uuid4())
        off_mem_id = str(uuid.uuid4())
        off_case_id = str(uuid.uuid4())
        batch_payload = {
            "households": [
                {
                    "client_id": off_hh_id,
                    "household_code": "HH-OFFLINE-1",
                    "district": "Tiruchirappalli",
                }
            ],
            "members": [
                {
                    "client_id": off_mem_id,
                    "household_id": off_hh_id,
                    "pseudonym": "Member-Offline-1",
                    "age_years": 26,
                    "sex": "f",
                    "pregnancy_status": "pregnant",
                }
            ],
            "triage_cases": [
                {
                    "client_id": off_case_id,
                    "member_id": off_mem_id,
                    "language": "ta",
                    "raw_input": "கர்ப்ப காலத்தில் ரத்தப்போக்கு",
                    "final_level": "RED",
                    "reasons": ["[PREG_001 v1] கர்ப்ப காலத்தில் ரத்தப்போக்கு அவசர நிலை."],
                    "rule_hits": [{"rule_id": "PREG_001", "version": 1}],
                }
            ],
        }

        sync1 = client.post("/sync/batch", headers=h_a, json=batch_payload)
        assert sync1.status_code == 200
        assert sync1.json()["created_count"] == 3
        assert sync1.json()["conflict_count"] == 0

        # Exact same batch twice creates NO duplicates
        sync2 = client.post("/sync/batch", headers=h_a, json=batch_payload)
        assert sync2.status_code == 200
        assert sync2.json()["created_count"] == 0
        assert sync2.json()["already_synced_count"] == 3
        assert sync2.json()["conflict_count"] == 0

        with app.state.session_factory() as db:
            assert db.query(Household).count() == 3
            assert db.query(Member).count() == 1
            assert db.query(Case).count() == 1
            assert db.query(TriageSession).count() == 1

        # ASHA B syncing the same client_id produces a clear conflict
        conflict_sync = client.post("/sync/batch", headers=h_b, json=batch_payload)
        assert conflict_sync.status_code == 200
        assert conflict_sync.json()["conflict_count"] == 3

        # Case timeline + invalid transition check + Tamil slip PDF
        tl = client.get(f"/cases/{off_case_id}/timeline", headers=h_a)
        assert tl.status_code == 200
        assert tl.json()["current_state"] == "triaged"

        bad_step = client.post(
            f"/cases/{off_case_id}/steps",
            headers=h_a,
            json={"to_state": "discharged"},
        )
        assert bad_step.status_code == 409

        adv = client.post(
            f"/cases/{off_case_id}/steps",
            headers=h_a,
            json={"to_state": "facility_advised", "facility_name": "SYNTHETIC GH", "note": "Advised 108"},
        )
        assert adv.status_code == 200
        assert adv.json()["current_state"] == "facility_advised"

        slip_resp = client.get(f"/cases/{off_case_id}/slip.pdf", headers=h_a, params={"lang": "ta"})
        assert slip_resp.status_code == 200
        assert slip_resp.headers["content-type"] == "application/pdf"
        assert slip_resp.content.startswith(b"%PDF-")
        assert b"NotoSansTamil" in slip_resp.content

        reader = PdfReader(BytesIO(slip_resp.content))
        assert len(reader.pages) == 1
        extracted = reader.pages[0].extract_text() or ""
        assert any("\u0B80" <= ch <= "\u0BFF" for ch in extracted)
        assert "share_token=" in extracted

        # Verify read-only share_token from QR URL grants timeline access without Bearer header
        import re
        joined_text = "".join(line.strip() for line in extracted.splitlines())
        match = re.search(r"share_token=([A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+)", joined_text)
        assert match is not None
        share_token = match.group(1)
        ro_tl = client.get(f"/cases/{off_case_id}/timeline", params={"share_token": share_token})
        assert ro_tl.status_code == 200
        assert ro_tl.json()["case_id"] == off_case_id
