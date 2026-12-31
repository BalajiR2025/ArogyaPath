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


def _inspector() -> sa.Inspector | None:
    try:
        return sa.inspect(op.get_bind())
    except sa.exc.NoInspectionAvailable:
        return None


def upgrade() -> None:
    """Add hospital-reported status columns on facilities idempotently."""
    insp = _inspector()
    cols = {c["name"] for c in insp.get_columns("facilities")} if insp else set()
    if "hospital_note" not in cols:
        op.add_column("facilities", sa.Column("hospital_note", sa.Text(), nullable=True))
    if "hospital_reported_at" not in cols:
        op.add_column(
            "facilities",
            sa.Column("hospital_reported_at", sa.DateTime(timezone=True), nullable=True),
        )


def downgrade() -> None:
    """Drop hospital-reported columns on facilities idempotently."""
    insp = _inspector()
    cols = (
        {c["name"] for c in insp.get_columns("facilities")}
        if insp
        else {"hospital_note", "hospital_reported_at"}
    )
    if "hospital_reported_at" in cols:
        op.drop_column("facilities", "hospital_reported_at")
    if "hospital_note" in cols:
        op.drop_column("facilities", "hospital_note")
