"""Add per-key-alias tracking, status, and cooldown_until to llm_daily_usage and llm_call_logs.

Revision ID: 0008_llm_key_pool_tracking
Revises: 0007_schema_sync_is_major_llm_usage
Create Date: 2026-12-31 15:35:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0008_llm_key_pool_tracking"
down_revision: Union[str, Sequence[str], None] = "0007_schema_sync_is_major_llm_usage"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _inspector() -> sa.Inspector | None:
    try:
        return sa.inspect(op.get_bind())
    except sa.exc.NoInspectionAvailable:
        return None


def upgrade() -> None:
    """Extend llm_daily_usage and llm_call_logs with key_alias, status, and cooldown_until idempotently."""
    insp = _inspector()

    daily_cols = {c["name"] for c in insp.get_columns("llm_daily_usage")} if insp else set()
    daily_idxs = {i["name"] for i in insp.get_indexes("llm_daily_usage")} if insp else set()
    daily_uqs = {u["name"] for u in insp.get_unique_constraints("llm_daily_usage")} if insp else {"uq_llm_daily_provider_date"}
    with op.batch_alter_table("llm_daily_usage") as batch_op:
        if "key_alias" not in daily_cols:
            batch_op.add_column(
                sa.Column("key_alias", sa.String(length=64), nullable=False, server_default="default")
            )
        if "status" not in daily_cols:
            batch_op.add_column(
                sa.Column("status", sa.String(length=24), nullable=False, server_default="healthy")
            )
        if "cooldown_until" not in daily_cols:
            batch_op.add_column(
                sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True)
            )
        if "uq_llm_daily_provider_date" in daily_uqs:
            batch_op.drop_constraint("uq_llm_daily_provider_date", type_="unique")
        if "uq_llm_daily_provider_key_date" not in daily_uqs:
            batch_op.create_unique_constraint(
                "uq_llm_daily_provider_key_date", ["provider", "key_alias", "usage_date"]
            )
        if "ix_llm_daily_usage_key_alias" not in daily_idxs:
            batch_op.create_index("ix_llm_daily_usage_key_alias", ["key_alias"], unique=False)

    log_cols = {c["name"] for c in insp.get_columns("llm_call_logs")} if insp else set()
    log_idxs = {i["name"] for i in insp.get_indexes("llm_call_logs")} if insp else set()
    with op.batch_alter_table("llm_call_logs") as batch_op:
        if "key_alias" not in log_cols:
            batch_op.add_column(
                sa.Column("key_alias", sa.String(length=64), nullable=False, server_default="default")
            )
        if "ix_llm_call_logs_key_alias" not in log_idxs:
            batch_op.create_index("ix_llm_call_logs_key_alias", ["key_alias"], unique=False)


def downgrade() -> None:
    """Revert per-key-alias tracking columns idempotently."""
    insp = _inspector()
    if insp is None:
        return

    if insp.has_table("llm_call_logs"):
        log_cols = {c["name"] for c in insp.get_columns("llm_call_logs")}
        log_idxs = {i["name"] for i in insp.get_indexes("llm_call_logs")}
        with op.batch_alter_table("llm_call_logs") as batch_op:
            if "ix_llm_call_logs_key_alias" in log_idxs:
                batch_op.drop_index("ix_llm_call_logs_key_alias")
            if "key_alias" in log_cols:
                batch_op.drop_column("key_alias")

    if insp.has_table("llm_daily_usage"):
        daily_cols = {c["name"] for c in insp.get_columns("llm_daily_usage")}
        daily_idxs = {i["name"] for i in insp.get_indexes("llm_daily_usage")}
        daily_uqs = {u["name"] for u in insp.get_unique_constraints("llm_daily_usage")}
        with op.batch_alter_table("llm_daily_usage") as batch_op:
            if "ix_llm_daily_usage_key_alias" in daily_idxs:
                batch_op.drop_index("ix_llm_daily_usage_key_alias")
            if "uq_llm_daily_provider_key_date" in daily_uqs:
                batch_op.drop_constraint("uq_llm_daily_provider_key_date", type_="unique")
            if "uq_llm_daily_provider_date" not in daily_uqs:
                batch_op.create_unique_constraint(
                    "uq_llm_daily_provider_date", ["provider", "usage_date"]
                )
            if "cooldown_until" in daily_cols:
                batch_op.drop_column("cooldown_until")
            if "status" in daily_cols:
                batch_op.drop_column("status")
            if "key_alias" in daily_cols:
                batch_op.drop_column("key_alias")
