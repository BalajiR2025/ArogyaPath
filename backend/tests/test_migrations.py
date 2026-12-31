"""Tests for Alembic initial migration up and down across all 16 tables."""

from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, inspect, text

EXPECTED_TABLES = {
    "users",
    "consents",
    "households",
    "members",
    "cases",
    "triage_sessions",
    "rule_hits",
    "rules",
    "facilities",
    "facility_capabilities",
    "schemes",
    "scheme_rules",
    "scheme_chunks",
    "pathway_steps",
    "reminders",
    "audit_log",
}


def test_alembic_upgrade_and_downgrade(tmp_path: Path) -> None:
    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "alembic_test.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    command.upgrade(alembic_cfg, "head")

    engine = create_engine(db_url)
    try:
        inspector = inspect(engine)
        tables = set(inspector.get_table_names())
        assert EXPECTED_TABLES.issubset(tables)

        # Verify required indexes
        assert any(
            idx["name"] == "ix_triage_sessions_case_id"
            for idx in inspector.get_indexes("triage_sessions")
        )
        assert any(
            idx["name"] == "ix_rule_hits_case_id" for idx in inspector.get_indexes("rule_hits")
        )
        assert any(
            idx["name"] == "ix_facilities_lat_lon" for idx in inspector.get_indexes("facilities")
        )
        assert any(idx["name"] == "ix_rules_status" for idx in inspector.get_indexes("rules"))

        # Verify SQLite append-only audit triggers exist
        with engine.connect() as conn:
            trigger_names = {
                row[0]
                for row in conn.execute(
                    text("SELECT name FROM sqlite_master WHERE type = 'trigger'")
                ).fetchall()
            }
            assert {"trg_audit_log_no_update", "trg_audit_log_no_delete"}.issubset(trigger_names)

        # Downgrade to base and confirm all 16 tables are removed
        command.downgrade(alembic_cfg, "base")
        inspector_after = inspect(create_engine(db_url))
        tables_after = set(inspector_after.get_table_names())
        assert EXPECTED_TABLES.isdisjoint(tables_after)

        # Re-upgrade cleanly
        command.upgrade(alembic_cfg, "head")
        tables_reup = set(inspect(engine).get_table_names())
        assert EXPECTED_TABLES.issubset(tables_reup)
        assert {"llm_daily_usage", "llm_call_logs"}.issubset(tables_reup)

        # Verify zero unmigrated model drift via `alembic check`
        command.check(alembic_cfg)
    finally:
        engine.dispose()


def test_alembic_postgresql_sql_generation(capsys) -> None:
    """Verify PostgreSQL DDL compiles cleanly from empty database to head."""
    backend_dir = Path(__file__).resolve().parents[1]
    pg_cfg = Config(str(backend_dir / "alembic.ini"))
    pg_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    pg_cfg.set_main_option(
        "sqlalchemy.url",
        "postgresql+psycopg://arogyapath:arogyapath@localhost:5432/arogyapath",
    )
    command.upgrade(pg_cfg, "head", sql=True)
    rendered = capsys.readouterr().out
    assert "CREATE TABLE facilities" in rendered
    assert "CREATE TABLE llm_daily_usage" in rendered
    assert "CREATE TABLE llm_call_logs" in rendered


def test_alembic_upgrade_head_twice_and_preexisting_0007_objects(tmp_path: Path) -> None:
    """Running upgrade head twice or on a DB with preexisting 0007 objects succeeds idempotently."""
    import os

    backend_dir = Path(__file__).resolve().parents[1]
    db_file = tmp_path / "idempotent_0007.db"
    db_url = f"sqlite:///{db_file.as_posix()}"

    alembic_cfg = Config(str(backend_dir / "alembic.ini"))
    alembic_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
    alembic_cfg.set_main_option("sqlalchemy.url", db_url)

    # Upgrade to 0006, then manually add 0007 objects before running upgrade head
    command.upgrade(alembic_cfg, "0006_staff_and_clinician_dashboards")
    engine = create_engine(db_url)
    try:
        with engine.begin() as conn:
            conn.execute(
                text("ALTER TABLE facilities ADD COLUMN is_major BOOLEAN NOT NULL DEFAULT 0")
            )
            conn.execute(
                text(
                    """
                    CREATE TABLE llm_daily_usage (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        provider VARCHAR(64) NOT NULL,
                        usage_date VARCHAR(10) NOT NULL,
                        request_count INTEGER NOT NULL DEFAULT 0,
                        failure_count INTEGER NOT NULL DEFAULT 0,
                        last_error VARCHAR(256),
                        updated_at DATETIME NOT NULL,
                        CONSTRAINT uq_llm_daily_provider_date UNIQUE (provider, usage_date)
                    )
                    """
                )
            )
            conn.execute(
                text(
                    """
                    CREATE TABLE llm_call_logs (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        provider VARCHAR(64) NOT NULL,
                        model VARCHAR(128) NOT NULL,
                        latency_ms FLOAT NOT NULL,
                        outcome VARCHAR(64) NOT NULL,
                        created_at DATETIME NOT NULL
                    )
                    """
                )
            )
    finally:
        engine.dispose()

    # Now upgrade head twice in a row
    command.upgrade(alembic_cfg, "head")
    command.upgrade(alembic_cfg, "head")

    engine2 = create_engine(db_url)
    try:
        insp = inspect(engine2)
        assert "is_major" in {c["name"] for c in insp.get_columns("facilities")}
        assert "key_alias" in {c["name"] for c in insp.get_columns("llm_daily_usage")}
        assert "key_alias" in {c["name"] for c in insp.get_columns("llm_call_logs")}
    finally:
        engine2.dispose()

    # Optional PostgreSQL check if TEST_POSTGRES_URL is provided
    pg_url = os.environ.get("TEST_POSTGRES_URL", "").strip()
    if pg_url:
        pg_cfg = Config(str(backend_dir / "alembic.ini"))
        pg_cfg.set_main_option("script_location", str(backend_dir / "alembic"))
        pg_cfg.set_main_option("sqlalchemy.url", pg_url)
        command.upgrade(pg_cfg, "head")
        command.upgrade(pg_cfg, "head")
