"""Sync facilities.is_major, llm_daily_usage, llm_call_logs, and unique indexes.

Revision ID: 0007_schema_sync_is_major_llm_usage
Revises: 0006_staff_and_clinician_dashboards
Create Date: 2026-12-31 15:25:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0007_schema_sync_is_major_llm_usage"
down_revision: Union[str, Sequence[str], None] = "0006_staff_and_clinician_dashboards"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _inspector() -> sa.Inspector | None:
    try:
        return sa.inspect(op.get_bind())
    except sa.exc.NoInspectionAvailable:
        return None


def upgrade() -> None:
    """Apply missing tables, columns, and unique index definitions idempotently."""
    insp = _inspector()
    if insp is None:
        fac_cols: set[str] = set()
        fac_idxs: set[str] = set()
    else:
        fac_cols = {c["name"] for c in insp.get_columns("facilities")}
        fac_idxs = {i["name"] for i in insp.get_indexes("facilities")}
    with op.batch_alter_table("facilities") as batch_op:
        if "is_major" not in fac_cols:
            batch_op.add_column(
                sa.Column("is_major", sa.Boolean(), nullable=False, server_default=sa.false())
            )
        if "ix_facilities_is_major" not in fac_idxs:
            batch_op.create_index("ix_facilities_is_major", ["is_major"], unique=False)
        if "ix_facilities_district_major_class" not in fac_idxs:
            batch_op.create_index(
                "ix_facilities_district_major_class",
                ["district", "is_major", "facility_class"],
                unique=False,
            )

    if insp is None or not insp.has_table("llm_daily_usage"):
        op.create_table(
            "llm_daily_usage",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("provider", sa.String(length=64), nullable=False),
            sa.Column("usage_date", sa.String(length=10), nullable=False),
            sa.Column("request_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("failure_count", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("last_error", sa.String(length=256), nullable=True),
            sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
            sa.UniqueConstraint("provider", "usage_date", name="uq_llm_daily_provider_date"),
        )
    daily_idxs = {i["name"] for i in insp.get_indexes("llm_daily_usage")} if (insp is not None and insp.has_table("llm_daily_usage")) else set()
    if "ix_llm_daily_usage_provider" not in daily_idxs:
        op.create_index("ix_llm_daily_usage_provider", "llm_daily_usage", ["provider"], unique=False)
    if "ix_llm_daily_usage_usage_date" not in daily_idxs:
        op.create_index("ix_llm_daily_usage_usage_date", "llm_daily_usage", ["usage_date"], unique=False)

    if insp is None or not insp.has_table("llm_call_logs"):
        op.create_table(
            "llm_call_logs",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("provider", sa.String(length=64), nullable=False),
            sa.Column("model", sa.String(length=128), nullable=False),
            sa.Column("latency_ms", sa.Float(), nullable=False),
            sa.Column("outcome", sa.String(length=64), nullable=False),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    log_idxs = {i["name"] for i in insp.get_indexes("llm_call_logs")} if (insp is not None and insp.has_table("llm_call_logs")) else set()
    if "ix_llm_call_logs_provider" not in log_idxs:
        op.create_index("ix_llm_call_logs_provider", "llm_call_logs", ["provider"], unique=False)
    if "ix_llm_call_logs_created_at" not in log_idxs:
        op.create_index("ix_llm_call_logs_created_at", "llm_call_logs", ["created_at"], unique=False)

    hh_idxs = {i["name"]: i for i in insp.get_indexes("households")} if insp is not None else {}
    if "ix_households_household_code" not in hh_idxs or not hh_idxs["ix_households_household_code"].get("unique"):
        with op.batch_alter_table("households") as batch_op:
            if "ix_households_household_code" in hh_idxs or insp is None:
                batch_op.drop_index("ix_households_household_code")
            batch_op.create_index("ix_households_household_code", ["household_code"], unique=True)

    user_idxs = {i["name"]: i for i in insp.get_indexes("users")} if insp is not None else {}
    if "ix_users_username" not in user_idxs or not user_idxs["ix_users_username"].get("unique"):
        with op.batch_alter_table("users") as batch_op:
            if "ix_users_username" in user_idxs or insp is None:
                batch_op.drop_index("ix_users_username")
            batch_op.create_index("ix_users_username", ["username"], unique=True)


def downgrade() -> None:
    """Revert schema sync changes idempotently."""
    insp = _inspector()
    if insp is None:
        return

    user_idxs = {i["name"]: i for i in insp.get_indexes("users")}
    if "ix_users_username" in user_idxs and user_idxs["ix_users_username"].get("unique"):
        with op.batch_alter_table("users") as batch_op:
            batch_op.drop_index("ix_users_username")
            batch_op.create_index("ix_users_username", ["username"], unique=False)

    hh_idxs = {i["name"]: i for i in insp.get_indexes("households")}
    if "ix_households_household_code" in hh_idxs and hh_idxs["ix_households_household_code"].get("unique"):
        with op.batch_alter_table("households") as batch_op:
            batch_op.drop_index("ix_households_household_code")
            batch_op.create_index("ix_households_household_code", ["household_code"], unique=False)

    if insp.has_table("llm_call_logs"):
        log_idxs = {i["name"] for i in insp.get_indexes("llm_call_logs")}
        if "ix_llm_call_logs_created_at" in log_idxs:
            op.drop_index("ix_llm_call_logs_created_at", table_name="llm_call_logs")
        if "ix_llm_call_logs_provider" in log_idxs:
            op.drop_index("ix_llm_call_logs_provider", table_name="llm_call_logs")
        op.drop_table("llm_call_logs")

    if insp.has_table("llm_daily_usage"):
        daily_idxs = {i["name"] for i in insp.get_indexes("llm_daily_usage")}
        if "ix_llm_daily_usage_usage_date" in daily_idxs:
            op.drop_index("ix_llm_daily_usage_usage_date", table_name="llm_daily_usage")
        if "ix_llm_daily_usage_provider" in daily_idxs:
            op.drop_index("ix_llm_daily_usage_provider", table_name="llm_daily_usage")
        op.drop_table("llm_daily_usage")

    if insp.has_table("facilities"):
        fac_cols = {c["name"] for c in insp.get_columns("facilities")}
        fac_idxs = {i["name"] for i in insp.get_indexes("facilities")}
        with op.batch_alter_table("facilities") as batch_op:
            if "ix_facilities_district_major_class" in fac_idxs:
                batch_op.drop_index("ix_facilities_district_major_class")
            if "ix_facilities_is_major" in fac_idxs:
                batch_op.drop_index("ix_facilities_is_major")
            if "is_major" in fac_cols:
                batch_op.drop_column("is_major")
