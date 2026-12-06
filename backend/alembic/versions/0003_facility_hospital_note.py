"""Add hospital_note and hospital_reported_at columns to facilities.

Revision ID: 0003_facility_hospital_note
Revises: 0002_reminder_sent_at
Create Date: 2026-12-05 13:10:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0003_facility_hospital_note"
down_revision: Union[str, Sequence[str], None] = "0002_reminder_sent_at"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add hospital-reported status columns on facilities."""
    op.add_column("facilities", sa.Column("hospital_note", sa.Text(), nullable=True))
    op.add_column(
        "facilities",
        sa.Column("hospital_reported_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    """Drop hospital-reported columns on facilities."""
    op.drop_column("facilities", "hospital_reported_at")
    op.drop_column("facilities", "hospital_note")
