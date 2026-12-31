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


def _inspector() -> sa.Inspector | None:
    try:
        return sa.inspect(op.get_bind())
    except sa.exc.NoInspectionAvailable:
        return None


def upgrade() -> None:
    """Add real-facility metadata and verification provenance columns idempotently."""
    insp = _inspector()
    cols = {c["name"] for c in insp.get_columns("facilities")} if insp else set()
    idxs = {i["name"] for i in insp.get_indexes("facilities")} if insp else set()
    if "facility_class" not in cols:
        op.add_column(
            "facilities",
            sa.Column("facility_class", sa.String(32), nullable=False, server_default="clinic"),
        )
    if "confidence_tier" not in cols:
        op.add_column(
            "facilities",
            sa.Column("confidence_tier", sa.String(16), nullable=False, server_default="mapped"),
        )
    if "pincode" not in cols:
        op.add_column("facilities", sa.Column("pincode", sa.String(12), nullable=True))
    if "sources_json" not in cols:
        op.add_column("facilities", sa.Column("sources_json", sa.JSON(), nullable=True))
    if "verified_by" not in cols:
        op.add_column("facilities", sa.Column("verified_by", sa.String(128), nullable=True))
    if "verified_at" not in cols:
        op.add_column(
            "facilities", sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True)
        )
    if "ix_facilities_facility_class" not in idxs:
        op.create_index("ix_facilities_facility_class", "facilities", ["facility_class"])
    if "ix_facilities_confidence_tier" not in idxs:
        op.create_index("ix_facilities_confidence_tier", "facilities", ["confidence_tier"])
    if "ix_facilities_pincode" not in idxs:
        op.create_index("ix_facilities_pincode", "facilities", ["pincode"])


def downgrade() -> None:
    """Remove real-facility metadata columns idempotently."""
    insp = _inspector()
    cols = (
        {c["name"] for c in insp.get_columns("facilities")}
        if insp
        else {
            "verified_at",
            "verified_by",
            "sources_json",
            "pincode",
            "confidence_tier",
            "facility_class",
        }
    )
    idxs = (
        {i["name"] for i in insp.get_indexes("facilities")}
        if insp
        else {
            "ix_facilities_pincode",
            "ix_facilities_confidence_tier",
            "ix_facilities_facility_class",
        }
    )
    if "ix_facilities_pincode" in idxs:
        op.drop_index("ix_facilities_pincode", table_name="facilities")
    if "ix_facilities_confidence_tier" in idxs:
        op.drop_index("ix_facilities_confidence_tier", table_name="facilities")
    if "ix_facilities_facility_class" in idxs:
        op.drop_index("ix_facilities_facility_class", table_name="facilities")
    for col in ("verified_at", "verified_by", "sources_json", "pincode", "confidence_tier", "facility_class"):
        if col in cols:
            op.drop_column("facilities", col)
