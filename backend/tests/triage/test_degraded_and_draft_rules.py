"""Tests for ALLOW_DRAFT_RULES defaults, /health & /version degraded flags, and AMBER minimum."""

from pathlib import Path
import secrets

from fastapi.testclient import TestClient

from app.core.config import Settings
from app.core.database import Base, create_db_engine
from app.main import create_app


def _make_client(tmp_path: Path, **setting_overrides) -> TestClient:
    db_path = tmp_path / "degraded.db"
    defaults = dict(
        database_url=f"sqlite:///{db_path.as_posix()}",
        jwt_secret=secrets.token_hex(32),
        llm_provider="none",
        allow_external_llm=False,
    )
    defaults.update(setting_overrides)
    settings = Settings(**defaults)
    engine = create_db_engine(settings.database_url)
    Base.metadata.create_all(bind=engine)
    engine.dispose()
    return TestClient(create_app(settings=settings))


def test_development_defaults_load_drafts_and_not_degraded(tmp_path: Path) -> None:
    """In development, ALLOW_DRAFT_RULES defaults to True and /health + /version report rules_draft_used."""
    settings = Settings(
        environment="development",
        allow_draft_rules=None,
        database_url=f"sqlite:///{(tmp_path / 'dev.db').as_posix()}",
        jwt_secret=secrets.token_hex(32),
    )
    assert settings.allow_draft_rules is True

    client = _make_client(tmp_path, environment="development", allow_draft_rules=None)
    health = client.get("/health").json()
    version = client.get("/version").json()
    assert health["rules_loaded"] > 0
    assert health["rules_draft_used"] is True
    assert health["degraded"] is False
    assert version["allow_draft_rules"] is True
    assert version["rules_loaded"] == health["rules_loaded"]
    assert version["rules_draft_used"] is True
    assert version["degraded"] is False


def test_production_without_approved_rules_reports_degraded_and_enforces_amber(
    tmp_path: Path,
) -> None:
    """In production with 0 approved rules, /health & /version set degraded=True and triage enforces AMBER min."""
    settings = Settings(
        environment="production",
        allow_draft_rules=None,
        database_url=f"sqlite:///{(tmp_path / 'prod.db').as_posix()}",
        jwt_secret=secrets.token_hex(32),
    )
    assert settings.allow_draft_rules is False

    client = _make_client(tmp_path, environment="production", allow_draft_rules=None)
    health = client.get("/health").json()
    version = client.get("/version").json()
    assert health["rules_loaded"] == 0
    assert health["degraded"] is True
    assert version["rules_loaded"] == 0
    assert version["degraded"] is True
    assert version["allow_draft_rules"] is False

    # Anonymous triage session -> mild complaint must be at least AMBER when 0 rules are loaded
    anon = client.post("/auth/anonymous").json()
    headers = {"Authorization": f"Bearer {anon['access_token']}"}
    assert (
        client.post(
            "/consents",
            headers=headers,
            json={"purpose": "triage_navigation", "text_version": "v1", "granted": True},
        ).status_code
        == 201
    )
    res = client.post(
        "/triage/start",
        headers=headers,
        json={"text": "mild headache since morning", "language": "en"},
    )
    assert res.status_code == 201, res.text
    data = res.json()
    assert data["level"] in {"AMBER", "RED"}
