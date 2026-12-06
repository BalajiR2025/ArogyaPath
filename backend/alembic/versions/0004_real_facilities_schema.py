"""Add real facility source provenance, class, tier, pincode, and verification columns.

Revision ID: 0004_real_facilities_schema
Revises: 0003_facility_hospital_note
Create Date: 2026-12-05 23:20:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0004_real_facilities_schema"
down_revision: Union[str, Sequence[str], None] = "0003_facility_hospital_note"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Add real-facility metadata and verification provenance columns."""
    op.add_column(
        "facilities",
        sa.Column("facility_class", sa.String(32), nullable=False, server_default="clinic"),
    )
    op.add_column(
        "facilities",
        sa.Column("confidence_tier", sa.String(16), nullable=False, server_default="mapped"),
    )
    op.add_column("facilities", sa.Column("pincode", sa.String(12), nullable=True))
    op.add_column("facilities", sa.Column("sources_json", sa.JSON(), nullable=True))
    op.add_column("facilities", sa.Column("verified_by", sa.String(128), nullable=True))
    op.add_column(
        "facilities", sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True)
    )
    op.create_index("ix_facilities_facility_class", "facilities", ["facility_class"])
    op.create_index("ix_facilities_confidence_tier", "facilities", ["confidence_tier"])
    op.create_index("ix_facilities_pincode", "facilities", ["pincode"])


def downgrade() -> None:
    """Remove real-facility metadata columns."""
    op.drop_index("ix_facilities_pincode", table_name="facilities")
    op.drop_index("ix_facilities_confidence_tier", table_name="facilities")
    op.drop_index("ix_facilities_facility_class", table_name="facilities")
    op.drop_column("facilities", "verified_at")
    op.drop_column("facilities", "verified_by")
    op.drop_column("facilities", "sources_json")
    op.drop_column("facilities", "pincode")
    op.drop_column("facilities", "confidence_tier")
    op.drop_column("facilities", "facility_class")
