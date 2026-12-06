"""Tests for consent recording and consent enforcement on triage endpoints."""

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.core.consent import has_valid_consent
from app.core.database import Base
from app.main import create_app
from app.models.auth import Consent


def test_has_valid_consent_decision_helper(db_session: Session) -> None:
    subject = "anon_unit_1"
    assert has_valid_consent(db_session, subject_id=subject) is False

    db_session.add(
        Consent(
            subject_id=subject,
            subject_type="anon",
            purpose="triage_navigation",
            text_version="v1.0",
            granted=True,
        )
    )
    db_session.commit()
    assert has_valid_consent(db_session, subject_id=subject) is True
    assert has_valid_consent(db_session, subject_id=subject, purpose="other_purpose") is False

    # Revoking consent overrides earlier grant
    db_session.add(
        Consent(
            subject_id=subject,
            subject_type="anon",
            purpose="triage_navigation",
            text_version="v1.1",
            granted=False,
        )
    )
    db_session.commit()
    assert has_valid_consent(db_session, subject_id=subject) is False


def test_triage_requires_recorded_consent(client: TestClient) -> None:
    # Unauthenticated call rejected with 401
    assert client.post("/triage/sessions").status_code == 401

    anon = client.post("/auth/anonymous").json()
    headers = {"Authorization": f"Bearer {anon['access_token']}"}

    # Without recorded consent -> 403
    no_consent = client.post("/triage/sessions", headers=headers)
    assert no_consent.status_code == 403

    # Record consent for triage_navigation
    consent_resp = client.post(
        "/consents",
        headers=headers,
        json={
            "purpose": "triage_navigation",
            "text_version": "2026.1",
            "granted": True,
        },
    )
    assert consent_resp.status_code == 201
    body = consent_resp.json()
    assert body["subject_id"] == anon["anon_id"]
    assert body["purpose"] == "triage_navigation"
    assert body["text_version"] == "2026.1"
    assert body["granted"] is True
    assert body["created_at"]

    # With consent -> passes consent guard (reaches 501 stub rather than 403)
    with_consent = client.post("/triage/sessions", headers=headers)
    assert with_consent.status_code == 501

    # Withdrawing consent blocks triage again
    withdraw = client.post(
        "/consents",
        headers=headers,
        json={
            "purpose": "triage_navigation",
            "text_version": "2026.1",
            "granted": False,
        },
    )
    assert withdraw.status_code == 201
    assert client.post("/triage/sessions", headers=headers).status_code == 403


def test_anonymous_token_consent_and_triage_start_sequence_plus_cors(
    test_settings: Settings,
) -> None:
    """Verify full anon -> consent -> triage sequence, 401/403 enforcement, and 127.0.0.1/localhost CORS."""
    app = create_app(test_settings, llm_provider=None)
    Base.metadata.create_all(bind=app.state.engine)

    with TestClient(app) as tc:
        # Both localhost and 127.0.0.1 Vite origins are permitted by default CORS settings
        for origin in ("http://localhost:5173", "http://127.0.0.1:5173"):
            preflight = tc.options(
                "/triage/start",
                headers={
                    "Origin": origin,
                    "Access-Control-Request-Method": "POST",
                },
            )
            assert preflight.status_code == 200
            assert preflight.headers.get("access-control-allow-origin") == origin

        # Missing / invalid token -> 401
        assert (
            tc.post("/triage/start", json={"text": "fever", "language": "en"}).status_code == 401
        )
        assert (
            tc.post(
                "/triage/start",
                headers={"Authorization": "Bearer invalid.jwt.token"},
                json={"text": "fever", "language": "en"},
            ).status_code
            == 401
        )

        # Issue anonymous token -> 403 until consent is recorded
        anon_resp = tc.post("/auth/anonymous")
        assert anon_resp.status_code == 200
        anon_data = anon_resp.json()
        headers = {"Authorization": f"Bearer {anon_data['access_token']}"}
        assert (
            tc.post(
                "/triage/start",
                headers=headers,
                json={"text": "chest pain with sweating", "language": "en"},
            ).status_code
            == 403
        )

        # Record consent -> 201 on /triage/start for Tamil, Tanglish, and English
        c_resp = tc.post(
            "/consents",
            headers=headers,
            json={"purpose": "triage_navigation", "text_version": "2026.1", "granted": True},
        )
        assert c_resp.status_code == 201

        for lang_code, symptom_text in (
            ("ta", "நெஞ்சு வலி மற்றும் வியர்வை"),
            ("tg", "nenju vali romba irukku"),
            ("en", "chest pain with sweating"),
        ):
            t_resp = tc.post(
                "/triage/start",
                headers=headers,
                json={"text": symptom_text, "language": lang_code, "age_years": 45},
            )
            assert t_resp.status_code == 201, t_resp.text
            assert t_resp.json()["level"] == "RED"
