"""Seed initial admin, clinician, and ASHA accounts from environment variables."""

import os
from pathlib import Path
import sys

from sqlalchemy import select
from sqlalchemy.orm import Session

# Allow direct execution via `python scripts/seed_users.py` from backend/
BACKEND_DIR = Path(__file__).resolve().parents[1]
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from app.core.audit import AuditRepository  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine, create_session_factory  # noqa: E402
from app.core.security import Role, hash_password  # noqa: E402
from app.models.auth import User  # noqa: E402


def _load_dotenv_into_env() -> None:
    """Populate unset os.environ variables from local .env or parent .env without printing them."""
    for candidate in (BACKEND_DIR / ".env", BACKEND_DIR.parent / ".env"):
        if not candidate.exists():
            continue
        for raw_line in candidate.read_text(encoding="utf-8").splitlines():
            line = raw_line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            val = val.strip().strip('"').strip("'")
            if key and key not in os.environ:
                os.environ[key] = val


def _require_env_password(env_var: str) -> str:
    """Read a required seed password from environment variables."""
    value = os.environ.get(env_var, "").strip()
    if not value:
        raise RuntimeError(f"Environment variable {env_var} is required to seed users")
    return value


def seed_default_users(db: Session) -> dict[str, str]:
    """Create synthetic admin, clinician, and ASHA users if they do not exist."""
    specs = [
        (
            os.environ.get("SEED_ADMIN_USERNAME", "admin"),
            Role.ADMIN,
            _require_env_password("SEED_ADMIN_PASSWORD"),
            "System Admin (Synthetic)",
        ),
        (
            os.environ.get("SEED_CLINICIAN_USERNAME", "clinician1"),
            Role.CLINICIAN,
            _require_env_password("SEED_CLINICIAN_PASSWORD"),
            "Pilot Clinician (Synthetic)",
        ),
        (
            os.environ.get("SEED_ASHA_USERNAME", "asha1"),
            Role.ASHA,
            _require_env_password("SEED_ASHA_PASSWORD"),
            "Pilot ASHA Worker (Synthetic)",
        ),
    ]

    outcomes: dict[str, str] = {}
    audit = AuditRepository(db)

    for username, role, password, label in specs:
        existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
        if existing is not None:
            outcomes[username] = "exists"
            continue

        user = User(
            username=username,
            role=role.value,
            password_hash=hash_password(password),
            display_label=label,
            is_active=True,
        )
        db.add(user)
        db.flush()
        audit.log(
            actor="seed_users",
            actor_role="system",
            action="user.seeded",
            payload={"user_id": user.id, "username": username, "role": role.value},
        )
        outcomes[username] = "created"

    db.commit()
    return outcomes


def main() -> int:
    """CLI entrypoint for seeding initial accounts."""
    _load_dotenv_into_env()
    settings = get_settings()
    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as db:
            outcomes = seed_default_users(db)
            for username, status in outcomes.items():
                print(f"{username}: {status}")
    finally:
        engine.dispose()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
