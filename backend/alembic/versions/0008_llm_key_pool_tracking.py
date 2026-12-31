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


def upgrade() -> None:
    """Extend llm_daily_usage and llm_call_logs with key_alias, status, and cooldown_until."""
    with op.batch_alter_table("llm_daily_usage") as batch_op:
        batch_op.add_column(
            sa.Column("key_alias", sa.String(length=64), nullable=False, server_default="default")
        )
        batch_op.add_column(
            sa.Column("status", sa.String(length=24), nullable=False, server_default="healthy")
        )
        batch_op.add_column(
            sa.Column("cooldown_until", sa.DateTime(timezone=True), nullable=True)
        )
        batch_op.drop_constraint("uq_llm_daily_provider_date", type_="unique")
        batch_op.create_unique_constraint(
            "uq_llm_daily_provider_key_date", ["provider", "key_alias", "usage_date"]
        )
        batch_op.create_index("ix_llm_daily_usage_key_alias", ["key_alias"], unique=False)

    with op.batch_alter_table("llm_call_logs") as batch_op:
        batch_op.add_column(
            sa.Column("key_alias", sa.String(length=64), nullable=False, server_default="default")
        )
        batch_op.create_index("ix_llm_call_logs_key_alias", ["key_alias"], unique=False)


def downgrade() -> None:
    """Revert per-key-alias tracking columns."""
    with op.batch_alter_table("llm_call_logs") as batch_op:
        batch_op.drop_index("ix_llm_call_logs_key_alias")
        batch_op.drop_column("key_alias")

    with op.batch_alter_table("llm_daily_usage") as batch_op:
        batch_op.drop_index("ix_llm_daily_usage_key_alias")
        batch_op.drop_constraint("uq_llm_daily_provider_key_date", type_="unique")
        batch_op.create_unique_constraint(
            "uq_llm_daily_provider_date", ["provider", "usage_date"]
        )
        batch_op.drop_column("cooldown_until")
        batch_op.drop_column("status")
        batch_op.drop_column("key_alias")
