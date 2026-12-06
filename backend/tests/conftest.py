"""Shared pytest fixtures for backend core and triage tests."""

from collections.abc import Generator
from pathlib import Path
import secrets
import sys

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.config import Settings  # noqa: E402
from app.core.database import Base, create_db_engine, create_session_factory  # noqa: E402
from app.main import create_app  # noqa: E402
import app.models  # noqa: F401, E402


@pytest.fixture()
def test_settings(tmp_path: Path) -> Settings:
    """Create isolated Settings backed by a temporary SQLite database."""
    db_file = tmp_path / "test_arogyapath.db"
    return Settings(
        environment="test",
        database_url=f"sqlite:///{db_file.as_posix()}",
        jwt_secret=secrets.token_hex(32),
        cors_origins=["http://localhost:5173", "http://127.0.0.1:5173"],
        allow_draft_rules=True,
    )


@pytest.fixture()
def db_session(test_settings: Settings) -> Generator[Session, None, None]:
    """Yield an isolated SQLAlchemy Session without launching an ASGI TestClient."""
    engine = create_db_engine(test_settings.database_url)
    Base.metadata.create_all(bind=engine)
    session_factory = create_session_factory(engine)
    session = session_factory()
    try:
        yield session
    finally:
        session.close()
        engine.dispose()


@pytest.fixture()
def client(test_settings: Settings) -> Generator[TestClient, None, None]:
    """Yield a FastAPI TestClient with all 16 tables initialized."""
    app = create_app(test_settings)
    Base.metadata.create_all(bind=app.state.engine)
    with TestClient(app) as test_client:
        yield test_client
