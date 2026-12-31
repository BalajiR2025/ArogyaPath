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


def upgrade() -> None:
    """Apply missing tables, columns, and unique index definitions."""
    with op.batch_alter_table("facilities") as batch_op:
        batch_op.add_column(
            sa.Column("is_major", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.create_index("ix_facilities_is_major", ["is_major"], unique=False)
        batch_op.create_index(
            "ix_facilities_district_major_class",
            ["district", "is_major", "facility_class"],
            unique=False,
        )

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
    op.create_index("ix_llm_daily_usage_provider", "llm_daily_usage", ["provider"], unique=False)
    op.create_index(
        "ix_llm_daily_usage_usage_date", "llm_daily_usage", ["usage_date"], unique=False
    )

    op.create_table(
        "llm_call_logs",
        sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
        sa.Column("provider", sa.String(length=64), nullable=False),
        sa.Column("model", sa.String(length=128), nullable=False),
        sa.Column("latency_ms", sa.Float(), nullable=False),
        sa.Column("outcome", sa.String(length=64), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_llm_call_logs_provider", "llm_call_logs", ["provider"], unique=False)
    op.create_index("ix_llm_call_logs_created_at", "llm_call_logs", ["created_at"], unique=False)

    with op.batch_alter_table("households") as batch_op:
        batch_op.drop_index("ix_households_household_code")
        batch_op.create_index("ix_households_household_code", ["household_code"], unique=True)

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_index("ix_users_username")
        batch_op.create_index("ix_users_username", ["username"], unique=True)


def downgrade() -> None:
    """Revert schema sync changes."""
    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_index("ix_users_username")
        batch_op.create_index("ix_users_username", ["username"], unique=False)

    with op.batch_alter_table("households") as batch_op:
        batch_op.drop_index("ix_households_household_code")
        batch_op.create_index("ix_households_household_code", ["household_code"], unique=False)

    op.drop_index("ix_llm_call_logs_created_at", table_name="llm_call_logs")
    op.drop_index("ix_llm_call_logs_provider", table_name="llm_call_logs")
    op.drop_table("llm_call_logs")

    op.drop_index("ix_llm_daily_usage_usage_date", table_name="llm_daily_usage")
    op.drop_index("ix_llm_daily_usage_provider", table_name="llm_daily_usage")
    op.drop_table("llm_daily_usage")

    with op.batch_alter_table("facilities") as batch_op:
        batch_op.drop_index("ix_facilities_district_major_class")
        batch_op.drop_index("ix_facilities_is_major")
        batch_op.drop_column("is_major")
