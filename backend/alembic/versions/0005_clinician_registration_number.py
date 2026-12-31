"""Add optional clinician registration_number column to users for truthful rule attribution.

Revision ID: 0005_clinician_registration_number
Revises: 0004_real_facilities_schema
Create Date: 2026-12-06 09:10:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0005_clinician_registration_number"
down_revision: Union[str, Sequence[str], None] = "0004_real_facilities_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _inspector() -> sa.Inspector | None:
    try:
        return sa.inspect(op.get_bind())
    except sa.exc.NoInspectionAvailable:
        return None


def upgrade() -> None:
    """Add nullable registration_number column to users idempotently."""
    insp = _inspector()
    cols = {c["name"] for c in insp.get_columns("users")} if insp else set()
    if "registration_number" not in cols:
        op.add_column("users", sa.Column("registration_number", sa.String(64), nullable=True))


def downgrade() -> None:
    """Remove registration_number column from users idempotently."""
    insp = _inspector()
    cols = {c["name"] for c in insp.get_columns("users")} if insp else {"registration_number"}
    if "registration_number" in cols:
        op.drop_column("users", "registration_number")
