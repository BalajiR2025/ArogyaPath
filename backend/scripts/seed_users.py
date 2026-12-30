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

from datetime import datetime, timezone

from app.core.audit import AuditRepository  # noqa: E402
from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine, create_session_factory  # noqa: E402
from app.core.security import Role, hash_password  # noqa: E402
from app.models.auth import RoleAllowlist, User  # noqa: E402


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
    """Create synthetic admin, verified clinician, and ASHA users with matching allowlist rows."""
    specs = [
        (
            os.environ.get("SEED_ADMIN_USERNAME", "admin"),
            os.environ.get("SEED_ADMIN_EMAIL", "admin@arogyapath.local").strip().lower(),
            Role.ADMIN,
            _require_env_password("SEED_ADMIN_PASSWORD"),
            "System Admin (Synthetic)",
            None,
            None,
            True,
        ),
        (
            os.environ.get("SEED_CLINICIAN_USERNAME", "clinician1"),
            os.environ.get("SEED_CLINICIAN_EMAIL", "clinician1@arogyapath.local").strip().lower(),
            Role.CLINICIAN,
            _require_env_password("SEED_CLINICIAN_PASSWORD"),
            "Dr. Meenakshi Sundaram (Demo)",
            "Tamil Nadu Medical Council",
            "TNMC-DEMO-001",
            True,
        ),
        (
            os.environ.get("SEED_ASHA_USERNAME", "asha1"),
            os.environ.get("SEED_ASHA_EMAIL", "asha1@arogyapath.local").strip().lower(),
            Role.ASHA,
            _require_env_password("SEED_ASHA_PASSWORD"),
            "Pilot ASHA Worker (Synthetic)",
            None,
            None,
            True,
        ),
    ]

    outcomes: dict[str, str] = {}
    audit = AuditRepository(db)
    now = datetime.now(timezone.utc)

    for username, email, role, password, label, council, reg_no, is_verified in specs:
        allow = db.execute(select(RoleAllowlist).where(RoleAllowlist.email == email)).scalar_one_or_none()
        if allow is None:
            db.add(
                RoleAllowlist(
                    email=email,
                    role=role.value,
                    full_name=label,
                    council=council,
                    registration_number=reg_no,
                    is_verified=is_verified,
                    is_active=True,
                    added_by="seed_users",
                    verified_by="seed_users" if is_verified else None,
                    verified_at=now if is_verified else None,
                )
            )
            db.flush()

        existing = db.execute(select(User).where(User.username == username)).scalar_one_or_none()
        if existing is not None:
            if not existing.email:
                existing.email = email
            if role == Role.CLINICIAN:
                existing.council = existing.council or council
                existing.registration_number = existing.registration_number or reg_no
                existing.verified_by_admin = True
            outcomes[username] = "exists"
            continue

        user = User(
            username=username,
            email=email,
            role=role.value,
            password_hash=hash_password(password),
            display_label=label,
            council=council,
            registration_number=reg_no,
            verified_by_admin=is_verified,
            is_active=True,
        )
        db.add(user)
        db.flush()
        audit.log(
            actor="seed_users",
            actor_role="system",
            action="user.seeded",
            payload={
                "user_id": user.id,
                "username": username,
                "email": email,
                "role": role.value,
                "verified_by_admin": is_verified,
            },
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
