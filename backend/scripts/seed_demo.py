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

from app.core.config import get_settings  # noqa: E402
from app.core.database import create_db_engine, create_session_factory  # noqa: E402
from app.core.security import Principal, Role  # noqa: E402
from app.facilities.importer import DEFAULT_DISTRICTS_CSV, import_facilities_csv  # noqa: E402
from app.models.auth import Consent  # noqa: E402
from app.models.household import Household, Member  # noqa: E402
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

    # Synthetic household & member for scheme / ASHA demo
    existing_hh = db.execute(
        select(Household).where(Household.household_code == "HH-DEMO-TN-001")
    ).scalar_one_or_none()
    if existing_hh is None:
        hh = Household(
            household_code="HH-DEMO-TN-001",
            district="Tiruchirappalli",
            block="Manapparai",
            ration_card_type="PHH",
            income_band="below_72k",
        )
        db.add(hh)
        db.flush()
        db.add(
            Member(
                household_id=hh.id,
                pseudonym="Demo-Member-A",
                age_years=25,
                sex="f",
                pregnancy_status="pregnant",
                chronic_flags_json=["maternal_check"],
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
    if generated:
        print("Ephemeral demo credentials generated for unset env vars:")
        for k, v in generated.items():
            print(f"  {k}={v}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
