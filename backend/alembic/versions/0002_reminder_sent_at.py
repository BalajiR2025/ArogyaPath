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


def upgrade() -> None:
    """Add sent_at timestamp column to reminders."""
    op.add_column(
        "reminders",
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Remove sent_at column from reminders."""
    op.drop_column("reminders", "sent_at")
