"""Idempotent demo seed command: synthetic users, district facilities, scheme index, and 5 scenarios."""

import argparse
import os
from pathlib import Path
import secrets
import sys

from alembic import command
from alembic.config import Config
from sqlalchemy import select
from sqlalchemy.orm import Session

BACKEND_DIR = Path(__file__).resolve().parents[1]
REPO_ROOT = BACKEND_DIR.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from datetime import datetime, timezone

from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine, create_session_factory  # noqa: E402
from app.core.security import Principal, Role  # noqa: E402
from app.facilities.importer import DEFAULT_DISTRICTS_CSV, import_facilities_csv  # noqa: E402
from app.models.auth import Consent, User  # noqa: E402
from app.models.household import Household, Member  # noqa: E402
from app.models.pathway import Reminder  # noqa: E402
from app.models.triage import Case  # noqa: E402
from app.schemas.triage import TriageStartRequest  # noqa: E402
from app.schemes.embeddings import HashingEmbeddingBackend  # noqa: E402
from app.schemes.indexer import DEFAULT_CORPUS_DIR, build_scheme_index  # noqa: E402
from app.triage.service import TriageService  # noqa: E402
from scripts.seed_users import _load_dotenv_into_env, seed_default_users  # noqa: E402

DEMO_SCENARIOS = [
    {
        "subject_id": "demo_subj_a_cardiac",
        "language": "ta",
        "text": "கடுமையான நெஞ்சு வலியுடன் வியர்வை கொட்டுகிறது",
        "age_years": 54.0,
        "sex": "m",
        "pregnant": False,
    },
    {
        "subject_id": "demo_subj_b_pediatric",
        "language": "tg",
        "text": "kuzhanthaikku valippu varuthu, moochu vida kashtam",
        "age_years": 3.0,
        "sex": "m",
        "pregnant": False,
    },
    {
        "subject_id": "demo_subj_c_maternity",
        "language": "tg",
        "text": "pregnant lady ku karpathil rathapokku varuthu",
        "age_years": 25.0,
        "sex": "f",
        "pregnant": True,
    },
    {
        "subject_id": "demo_subj_d_scheme",
        "language": "en",
        "text": "Mild cough only, denies chest pain and denies fits",
        "age_years": 31.0,
        "sex": "f",
        "pregnant": False,
    },
    {
        "subject_id": "demo_subj_e_emergency",
        "language": "en",
        "text": "Severe bleeding from leg wound after road accident",
        "age_years": 40.0,
        "sex": "m",
        "pregnant": False,
    },
]


def _ensure_demo_passwords(*, ephemeral: bool) -> dict[str, str]:
    _load_dotenv_into_env()
    generated: dict[str, str] = {}
    for env_key in ("SEED_ADMIN_PASSWORD", "SEED_CLINICIAN_PASSWORD", "SEED_ASHA_PASSWORD"):
        existing = os.environ.get(env_key, "").strip()
        if not existing:
            if not ephemeral:
                raise RuntimeError(
                    f"Environment variable {env_key} is required (or pass --ephemeral-passwords)"
                )
            token = secrets.token_urlsafe(12)
            os.environ[env_key] = token
            generated[env_key] = token
    return generated


def seed_demo_data(db: Session, *, index_dir: Path | None = None) -> dict[str, int]:
    """Seed users, district facilities, scheme index, household, and the 5 demo scenarios."""
    user_outcomes = seed_default_users(db)
    fac_summary = import_facilities_csv(db, DEFAULT_DISTRICTS_CSV)

    eval_corpus = REPO_ROOT / "evaluation" / "data" / "eval_scheme_corpus"
    corpus_dir = DEFAULT_CORPUS_DIR if (DEFAULT_CORPUS_DIR / "manifest.yaml").exists() else eval_corpus
    settings = get_settings()
    resolved_index_dir = index_dir or (BACKEND_DIR / settings.schemes_index_dir)
    chunk_count = build_scheme_index(
        db,
        corpus_dir=corpus_dir,
        index_dir=resolved_index_dir,
        embedding_backend=HashingEmbeddingBackend(dimension=256),
    )

    # 2 synthetic households owned by the seeded ASHA worker + due-today reminder
    asha_username = os.environ.get("SEED_ASHA_USERNAME", "asha1")
    asha_user = db.execute(select(User).where(User.username == asha_username)).scalar_one_or_none()
    asha_user_id = asha_user.id if asha_user is not None else None

    demo_households = [
        {
            "code": "HH-DEMO-TN-001",
            "district": "Chennai",
            "block": "Teynampet",
            "ration_card_type": "PHH",
            "income_band": "below_72k",
            "members": [
                ("Demo-Member-A", 25, "f", "pregnant", ["maternal_check"]),
                ("Demo-Member-B", 4, "m", "not_pregnant", ["immunisation_due"]),
            ],
        },
        {
            "code": "HH-DEMO-TN-002",
            "district": "Kancheepuram",
            "block": "Sriperumbudur",
            "ration_card_type": "AAY",
            "income_band": "below_72k",
            "members": [
                ("Demo-Member-C", 64, "m", "not_pregnant", ["hypertension_followup"]),
            ],
        },
    ]

    first_member_id: str | None = None
    for hh_spec in demo_households:
        existing_hh = db.execute(
            select(Household).where(Household.household_code == hh_spec["code"])
        ).scalar_one_or_none()
        if existing_hh is None:
            existing_hh = Household(
                household_code=hh_spec["code"],
                asha_user_id=asha_user_id,
                district=hh_spec["district"],
                block=hh_spec["block"],
                ration_card_type=hh_spec["ration_card_type"],
                income_band=hh_spec["income_band"],
            )
            db.add(existing_hh)
            db.flush()
            for pseudo, age, sex, preg, flags in hh_spec["members"]:
                m = Member(
                    household_id=existing_hh.id,
                    pseudonym=pseudo,
                    age_years=age,
                    sex=sex,
                    pregnancy_status=preg,
                    chronic_flags_json=flags,
                )
                db.add(m)
                db.flush()
                if first_member_id is None:
                    first_member_id = m.id
        elif existing_hh.asha_user_id is None and asha_user_id is not None:
            existing_hh.asha_user_id = asha_user_id
    db.commit()

    if asha_user is not None and first_member_id is not None:
        existing_asha_case = db.execute(
            select(Case).where(Case.member_id == first_member_id)
        ).scalar_one_or_none()
        if existing_asha_case is None:
            c = Case(
                subject_id=f"asha_member_{first_member_id[:8]}",
                member_id=first_member_id,
                created_by_user_id=asha_user.id,
                language="ta",
                current_triage_level="AMBER",
                status="open",
            )
            db.add(c)
            db.flush()
            db.add(
                Reminder(
                    case_id=c.id,
                    due_at=datetime.now(timezone.utc),
                    channel="in_app",
                    message="Follow up on antenatal check-up and blood pressure today.",
                    status="scheduled",
                )
            )
            db.commit()

    # Seed the 5 scenarios idempotently
    triage_svc = TriageService(llm_provider=None, allow_draft_rules=True)
    scenarios_created = 0
    for sc in DEMO_SCENARIOS:
        subj = str(sc["subject_id"])
        existing_case = db.execute(select(Case).where(Case.subject_id == subj)).scalar_one_or_none()
        if existing_case is not None:
            continue
        db.add(
            Consent(
                subject_id=subj,
                subject_type="anon",
                purpose="triage_navigation",
                text_version="v1",
                granted=True,
            )
        )
        db.commit()
        principal = Principal(subject_id=subj, role=Role.PATIENT, subject_type="anon")
        triage_svc.start_session(
            db,
            principal=principal,
            payload=TriageStartRequest(
                text=str(sc["text"]),
                language=str(sc["language"]),  # type: ignore[arg-type]
                age_years=float(sc["age_years"]),
                sex=str(sc["sex"]),  # type: ignore[arg-type]
                pregnant=bool(sc["pregnant"]),
            ),
        )
        scenarios_created += 1

    return {
        "users_total": len(user_outcomes),
        "facilities_total": fac_summary.total_rows,
        "scheme_chunks": chunk_count,
        "scenarios_created": scenarios_created,
    }


def _write_demo_accounts_doc() -> Path:
    """Write local gitignored docs/demo-accounts.md with current seeded staff credentials."""
    accounts = [
        (
            "Admin",
            os.environ.get("SEED_ADMIN_USERNAME", "admin"),
            os.environ.get("SEED_ADMIN_EMAIL", "admin@arogyapath.local"),
            os.environ.get("SEED_ADMIN_PASSWORD", ""),
            "/admin",
            "Verified (Bootstrap)",
        ),
        (
            "Clinician (Doctor)",
            os.environ.get("SEED_CLINICIAN_USERNAME", "clinician1"),
            os.environ.get("SEED_CLINICIAN_EMAIL", "clinician1@arogyapath.local"),
            os.environ.get("SEED_CLINICIAN_PASSWORD", ""),
            "/clinician",
            "Verified (Tamil Nadu Medical Council — TNMC-DEMO-001)",
        ),
        (
            "ASHA Worker",
            os.environ.get("SEED_ASHA_USERNAME", "asha1"),
            os.environ.get("SEED_ASHA_EMAIL", "asha1@arogyapath.local"),
            os.environ.get("SEED_ASHA_PASSWORD", ""),
            "/asha",
            "Active (2 sample households assigned)",
        ),
    ]
    lines = [
        "# ArogyaPath Local Demo Accounts (Gitignored)",
        "",
        "Generated by `make demo` (`backend/scripts/seed_demo.py`). **Do not commit this file.**",
        "Password login works only when `ALLOW_PASSWORD_LOGIN=true` outside production.",
        "",
        "| Role | Username | Email | Password | Dashboard | Status |",
        "|---|---|---|---|---|---|",
    ]
    for role, uname, email, pwd, route, status_txt in accounts:
        lines.append(f"| {role} | `{uname}` | `{email}` | `{pwd}` | `{route}` | {status_txt} |")
    lines.append("")

    out_path = REPO_ROOT / "docs" / "demo-accounts.md"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")

    print("\nDemo Staff Sign-In Details (also written to docs/demo-accounts.md):")
    for role, uname, email, pwd, route, _ in accounts:
        print(f"  [{role}] username={uname} email={email} password={pwd} dashboard={route}")
    return out_path


def main() -> int:
    """CLI entrypoint for `make demo`."""
    parser = argparse.ArgumentParser(description="Seed ArogyaPath demo database and indexes.")
    parser.add_argument(
        "--ephemeral-passwords",
        action="store_true",
        help="Generate ephemeral random seed passwords if env vars are unset.",
    )
    args = parser.parse_args()

    generated = _ensure_demo_passwords(ephemeral=args.ephemeral_passwords)
    settings = get_settings()

    alembic_cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", settings.database_url)
    command.upgrade(alembic_cfg, "head")

    engine = create_db_engine(settings.database_url)
    session_factory = create_session_factory(engine)
    try:
        with session_factory() as db:
            stats = seed_demo_data(db)
    finally:
        engine.dispose()

    print(f"Demo seed complete: {stats}")
    _write_demo_accounts_doc()
    if generated:
        print("(Random ephemeral passwords were generated for unset env vars above.)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
