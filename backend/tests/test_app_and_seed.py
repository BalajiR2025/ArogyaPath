"""Tests for health endpoint, request-ID middleware, CORS, error handler, and user seeding."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

from app.core.audit import AuditRepository
from app.core.config import Settings
from app.core.database import Base
from app.core.security import Role, verify_password
from app.main import create_app
from app.models.auth import User
from scripts.seed_users import seed_default_users


def test_health_request_id_and_cors(client: TestClient) -> None:
    resp = client.get("/health", headers={"Origin": "http://localhost:5173"})
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ok"
    assert body["service"] == "arogyapath-backend"
    assert "rules_loaded" in body
    assert "rules_draft_used" in body
    assert "degraded" in body
    assert resp.headers.get("X-Request-ID")
    assert resp.headers.get("access-control-allow-origin") == "http://localhost:5173"

    custom_resp = client.get("/health", headers={"X-Request-ID": "req-custom-123"})
    assert custom_resp.headers.get("X-Request-ID") == "req-custom-123"


def test_global_exception_handler_hides_stack_trace(test_settings: Settings) -> None:
    app = create_app(test_settings)
    Base.metadata.create_all(bind=app.state.engine)

    @app.get("/_boom")
    def boom() -> None:
        raise RuntimeError("sensitive internal detail that must not leak")

    with TestClient(app, raise_server_exceptions=False) as test_client:
        resp = test_client.get("/_boom", headers={"X-Request-ID": "req-err-9"})
        assert resp.status_code == 500
        body = resp.json()
        assert body == {"detail": "Internal server error", "request_id": "req-err-9"}
        assert "sensitive internal detail" not in resp.text
        assert "Traceback" not in resp.text


def test_seed_users_from_env_and_idempotency(
    db_session: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.delenv("SEED_ADMIN_PASSWORD", raising=False)
    monkeypatch.delenv("SEED_CLINICIAN_PASSWORD", raising=False)
    monkeypatch.delenv("SEED_ASHA_PASSWORD", raising=False)

    with pytest.raises(RuntimeError, match="SEED_ADMIN_PASSWORD"):
        seed_default_users(db_session)

    monkeypatch.setenv("SEED_ADMIN_PASSWORD", "test-admin-secret")
    monkeypatch.setenv("SEED_CLINICIAN_PASSWORD", "test-clinician-secret")
    monkeypatch.setenv("SEED_ASHA_PASSWORD", "test-asha-secret")

    first = seed_default_users(db_session)
    assert first == {"admin": "created", "clinician1": "created", "asha1": "created"}

    second = seed_default_users(db_session)
    assert second == {"admin": "exists", "clinician1": "exists", "asha1": "exists"}

    users = {u.username: u for u in db_session.query(User).all()}
    assert set(users.keys()) == {"admin", "clinician1", "asha1"}
    assert users["admin"].role == Role.ADMIN.value
    assert users["clinician1"].role == Role.CLINICIAN.value
    assert users["asha1"].role == Role.ASHA.value
    assert verify_password("test-admin-secret", users["admin"].password_hash) is True

    audit_status = AuditRepository(db_session).verify_chain()
    assert audit_status.valid is True
    assert audit_status.checked_count == 3
