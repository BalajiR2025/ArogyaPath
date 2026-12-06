"""Initial schema for all 16 ArogyaPath tables and append-only audit triggers.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-05 11:10:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

from app.models.auth import (
    POSTGRES_AUDIT_DELETE_TRIGGER,
    POSTGRES_AUDIT_TRIGGER_FN,
    POSTGRES_AUDIT_UPDATE_TRIGGER,
    SQLITE_AUDIT_DELETE_TRIGGER,
    SQLITE_AUDIT_UPDATE_TRIGGER,
)

revision: str = "0001_initial_schema"
down_revision: Union[str, Sequence[str], None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create all 16 core tables, indexes, foreign keys, and audit triggers."""
    op.create_table(
        "users",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("username", sa.String(length=64), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("password_hash", sa.String(length=255), nullable=False),
        sa.Column("display_label", sa.String(length=100), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("username"),
    )
    op.create_index("ix_users_username", "users", ["username"], unique=False)
    op.create_index("ix_users_role", "users", ["role"], unique=False)

    op.create_table(
        "consents",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("subject_id", sa.String(length=64), nullable=False),
        sa.Column("subject_type", sa.String(length=16), nullable=False),
        sa.Column("purpose", sa.String(length=64), nullable=False),
        sa.Column("text_version", sa.String(length=32), nullable=False),
        sa.Column("granted", sa.Boolean(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_consents_subject_id", "consents", ["subject_id"], unique=False)
    op.create_index("ix_consents_subject_purpose", "consents", ["subject_id", "purpose"], unique=False)

    op.create_table(
        "audit_log",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("actor_id", sa.String(length=64), nullable=False),
        sa.Column("actor_role", sa.String(length=24), nullable=False),
        sa.Column("action", sa.String(length=64), nullable=False),
        sa.Column("payload_json", sa.Text(), nullable=False),
        sa.Column("prev_hash", sa.String(length=64), nullable=False),
        sa.Column("payload_hash", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_audit_log_actor_id", "audit_log", ["actor_id"], unique=False)
    op.create_index("ix_audit_log_action", "audit_log", ["action"], unique=False)

    op.create_table(
        "facilities",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=160), nullable=False),
        sa.Column("facility_type", sa.String(length=48), nullable=False),
        sa.Column("district", sa.String(length=64), nullable=False),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("phone", sa.String(length=32), nullable=True),
        sa.Column("lat", sa.Float(), nullable=False),
        sa.Column("lon", sa.Float(), nullable=False),
        sa.Column("is_24x7", sa.Boolean(), nullable=False),
        sa.Column("accepts_108", sa.Boolean(), nullable=False),
        sa.Column("schemes_supported_json", sa.JSON(), nullable=True),
        sa.Column("source_url", sa.String(length=512), nullable=True),
        sa.Column("last_verified", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )
    op.create_index("ix_facilities_district", "facilities", ["district"], unique=False)
    op.create_index("ix_facilities_lat_lon", "facilities", ["lat", "lon"], unique=False)

    op.create_table(
        "schemes",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("code", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("name_ta", sa.String(length=200), nullable=True),
        sa.Column("level", sa.String(length=24), nullable=False),
        sa.Column("summary", sa.Text(), nullable=False),
        sa.Column("documents_required_json", sa.JSON(), nullable=True),
        sa.Column("source_url", sa.String(length=512), nullable=False),
        sa.Column("last_verified", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("code"),
    )

    op.create_table(
        "households",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("household_code", sa.String(length=64), nullable=False),
        sa.Column("asha_user_id", sa.String(length=36), nullable=True),
        sa.Column("district", sa.String(length=64), nullable=False),
        sa.Column("block", sa.String(length=64), nullable=True),
        sa.Column("village_or_ward", sa.String(length=64), nullable=True),
        sa.Column("income_band", sa.String(length=32), nullable=True),
        sa.Column("ration_card_type", sa.String(length=32), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["asha_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("household_code"),
    )
    op.create_index("ix_households_household_code", "households", ["household_code"], unique=False)
    op.create_index("ix_households_asha_user_id", "households", ["asha_user_id"], unique=False)

    op.create_table(
        "members",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("household_id", sa.String(length=36), nullable=False),
        sa.Column("pseudonym", sa.String(length=64), nullable=False),
        sa.Column("age_years", sa.Integer(), nullable=True),
        sa.Column("sex", sa.String(length=16), nullable=True),
        sa.Column("pregnancy_status", sa.String(length=32), nullable=True),
        sa.Column("chronic_flags_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["household_id"], ["households.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_members_household_id", "members", ["household_id"], unique=False)

    op.create_table(
        "rules",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("rule_code", sa.String(length=64), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("title", sa.String(length=160), nullable=False),
        sa.Column("yaml_body", sa.Text(), nullable=False),
        sa.Column("approved_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["approved_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("rule_code", "version", name="uq_rules_code_version"),
    )
    op.create_index("ix_rules_rule_code", "rules", ["rule_code"], unique=False)
    op.create_index("ix_rules_status", "rules", ["status"], unique=False)

    op.create_table(
        "facility_capabilities",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("facility_id", sa.String(length=36), nullable=False),
        sa.Column("capability_code", sa.String(length=64), nullable=False),
        sa.Column("available", sa.Boolean(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("last_verified", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["facility_id"], ["facilities.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("facility_id", "capability_code", name="uq_facility_capability"),
    )
    op.create_index(
        "ix_facility_capabilities_facility_id",
        "facility_capabilities",
        ["facility_id"],
        unique=False,
    )
    op.create_index(
        "ix_facility_capabilities_capability_code",
        "facility_capabilities",
        ["capability_code"],
        unique=False,
    )

    op.create_table(
        "scheme_rules",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("scheme_id", sa.String(length=36), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("yaml_body", sa.Text(), nullable=False),
        sa.Column("source_url", sa.String(length=512), nullable=False),
        sa.Column("last_verified", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["scheme_id"], ["schemes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scheme_rules_scheme_id", "scheme_rules", ["scheme_id"], unique=False)
    op.create_index("ix_scheme_rules_status", "scheme_rules", ["status"], unique=False)

    op.create_table(
        "scheme_chunks",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("scheme_id", sa.String(length=36), nullable=False),
        sa.Column("chunk_index", sa.Integer(), nullable=False),
        sa.Column("doc_title", sa.String(length=200), nullable=False),
        sa.Column("source_url", sa.String(length=512), nullable=False),
        sa.Column("content", sa.Text(), nullable=False),
        sa.Column("embedding_id", sa.String(length=64), nullable=True),
        sa.Column("last_verified", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["scheme_id"], ["schemes.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_scheme_chunks_scheme_id", "scheme_chunks", ["scheme_id"], unique=False)

    op.create_table(
        "cases",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("subject_id", sa.String(length=64), nullable=False),
        sa.Column("member_id", sa.String(length=36), nullable=True),
        sa.Column("created_by_user_id", sa.String(length=36), nullable=True),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("current_triage_level", sa.String(length=16), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("recommended_facility_id", sa.String(length=36), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["created_by_user_id"], ["users.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["member_id"], ["members.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(
            ["recommended_facility_id"], ["facilities.id"], ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_cases_subject_id", "cases", ["subject_id"], unique=False)
    op.create_index("ix_cases_member_id", "cases", ["member_id"], unique=False)
    op.create_index("ix_cases_created_by_user_id", "cases", ["created_by_user_id"], unique=False)
    op.create_index("ix_cases_status", "cases", ["status"], unique=False)

    op.create_table(
        "triage_sessions",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("subject_id", sa.String(length=64), nullable=False),
        sa.Column("raw_input", sa.Text(), nullable=False),
        sa.Column("normalized_input", sa.Text(), nullable=True),
        sa.Column("language", sa.String(length=16), nullable=False),
        sa.Column("extracted_symptoms_json", sa.JSON(), nullable=True),
        sa.Column("questions_asked_json", sa.JSON(), nullable=True),
        sa.Column("keyword_level", sa.String(length=16), nullable=True),
        sa.Column("rules_level", sa.String(length=16), nullable=True),
        sa.Column("llm_level", sa.String(length=16), nullable=True),
        sa.Column("final_level", sa.String(length=16), nullable=False),
        sa.Column("llm_status", sa.String(length=24), nullable=False),
        sa.Column("extraction_complete", sa.Boolean(), nullable=False),
        sa.Column("open_question_count", sa.Integer(), nullable=False),
        sa.Column("reasons_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_triage_sessions_case_id", "triage_sessions", ["case_id"], unique=False)
    op.create_index("ix_triage_sessions_subject_id", "triage_sessions", ["subject_id"], unique=False)
    op.create_index("ix_triage_sessions_final_level", "triage_sessions", ["final_level"], unique=False)

    op.create_table(
        "rule_hits",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("triage_session_id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("rule_id", sa.String(length=36), nullable=True),
        sa.Column("rule_code", sa.String(length=64), nullable=False),
        sa.Column("rule_version", sa.Integer(), nullable=False),
        sa.Column("severity", sa.String(length=16), nullable=False),
        sa.Column("matched_facts_json", sa.JSON(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["rule_id"], ["rules.id"], ondelete="SET NULL"),
        sa.ForeignKeyConstraint(["triage_session_id"], ["triage_sessions.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        "ix_rule_hits_triage_session_id", "rule_hits", ["triage_session_id"], unique=False
    )
    op.create_index("ix_rule_hits_case_id", "rule_hits", ["case_id"], unique=False)
    op.create_index("ix_rule_hits_rule_id", "rule_hits", ["rule_id"], unique=False)

    op.create_table(
        "pathway_steps",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("step_type", sa.String(length=32), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_pathway_steps_case_id", "pathway_steps", ["case_id"], unique=False)

    op.create_table(
        "reminders",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("case_id", sa.String(length=36), nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("channel", sa.String(length=24), nullable=False),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["case_id"], ["cases.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index("ix_reminders_case_id", "reminders", ["case_id"], unique=False)
    op.create_index("ix_reminders_due_at", "reminders", ["due_at"], unique=False)

    dialect_name = op.get_bind().dialect.name
    if dialect_name == "sqlite":
        op.execute(SQLITE_AUDIT_UPDATE_TRIGGER)
        op.execute(SQLITE_AUDIT_DELETE_TRIGGER)
    elif dialect_name == "postgresql":
        op.execute(POSTGRES_AUDIT_TRIGGER_FN)
        op.execute(POSTGRES_AUDIT_UPDATE_TRIGGER)
        op.execute(POSTGRES_AUDIT_DELETE_TRIGGER)


def downgrade() -> None:
    """Drop append-only audit triggers and all 16 core tables."""
    dialect_name = op.get_bind().dialect.name
    if dialect_name == "sqlite":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_log_no_update;")
        op.execute("DROP TRIGGER IF EXISTS trg_audit_log_no_delete;")
    elif dialect_name == "postgresql":
        op.execute("DROP TRIGGER IF EXISTS trg_audit_log_no_update ON audit_log;")
        op.execute("DROP TRIGGER IF EXISTS trg_audit_log_no_delete ON audit_log;")
        op.execute("DROP FUNCTION IF EXISTS prevent_audit_log_mutation();")

    op.drop_table("reminders")
    op.drop_table("pathway_steps")
    op.drop_table("rule_hits")
    op.drop_table("triage_sessions")
    op.drop_table("cases")
    op.drop_table("scheme_chunks")
    op.drop_table("scheme_rules")
    op.drop_table("facility_capabilities")
    op.drop_table("rules")
    op.drop_table("members")
    op.drop_table("households")
    op.drop_table("schemes")
    op.drop_table("facilities")
    op.drop_table("audit_log")
    op.drop_table("consents")
    op.drop_table("users")
