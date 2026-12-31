"""Add sent_at column to reminders table.

Revision ID: 0002_reminder_sent_at
Revises: 0001_initial_schema
Create Date: 2026-12-05 13:00:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0002_reminder_sent_at"
down_revision: Union[str, Sequence[str], None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _inspector() -> sa.Inspector | None:
    try:
        return sa.inspect(op.get_bind())
    except sa.exc.NoInspectionAvailable:
        return None


def upgrade() -> None:
    """Add sent_at timestamp column to reminders idempotently."""
    insp = _inspector()
    cols = {c["name"] for c in insp.get_columns("reminders")} if insp else set()
    if "sent_at" not in cols:
        op.add_column(
            "reminders",
            sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    """Remove sent_at column from reminders idempotently."""
    insp = _inspector()
    cols = {c["name"] for c in insp.get_columns("reminders")} if insp else {"sent_at"}
    if "sent_at" in cols:
        op.drop_column("reminders", "sent_at")
