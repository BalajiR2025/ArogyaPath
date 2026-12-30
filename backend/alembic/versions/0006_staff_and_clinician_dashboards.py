"""Add role_allowlist, user verification columns, clinician_feedback, and vignette_labels.

Revision ID: 0006_staff_and_clinician_dashboards
Revises: 0005_clinician_registration_number
Create Date: 2026-12-29 14:20:00
"""

from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa

revision: str = "0006_staff_and_clinician_dashboards"
down_revision: Union[str, Sequence[str], None] = "0005_clinician_registration_number"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Create staff allowlist, clinician feedback, vignette label tables and extend users."""
    with op.batch_alter_table("users") as batch_op:
        batch_op.add_column(sa.Column("email", sa.String(length=255), nullable=True))
        batch_op.add_column(sa.Column("google_sub", sa.String(length=128), nullable=True))
        batch_op.add_column(sa.Column("council", sa.String(length=120), nullable=True))
        batch_op.add_column(
            sa.Column("verified_by_admin", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.create_index("ix_users_email", ["email"], unique=True)
        batch_op.create_index("ix_users_google_sub", ["google_sub"], unique=True)

    op.create_table(
        "role_allowlist",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("email", sa.String(length=255), nullable=False),
        sa.Column("role", sa.String(length=20), nullable=False),
        sa.Column("full_name", sa.String(length=120), nullable=True),
        sa.Column("council", sa.String(length=120), nullable=True),
        sa.Column("registration_number", sa.String(length=64), nullable=True),
        sa.Column("is_verified", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("added_by", sa.String(length=64), nullable=True),
        sa.Column("verified_by", sa.String(length=64), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_role_allowlist_email", "role_allowlist", ["email"], unique=True)
    op.create_index("ix_role_allowlist_role", "role_allowlist", ["role"], unique=False)

    op.create_table(
        "clinician_feedback",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column(
            "triage_session_id",
            sa.String(length=36),
            sa.ForeignKey("triage_sessions.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column(
            "clinician_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("judgment", sa.String(length=32), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "triage_session_id", "clinician_user_id", name="uq_feedback_session_clinician"
        ),
    )
    op.create_index(
        "ix_clinician_feedback_triage_session_id",
        "clinician_feedback",
        ["triage_session_id"],
        unique=False,
    )
    op.create_index(
        "ix_clinician_feedback_clinician_user_id",
        "clinician_feedback",
        ["clinician_user_id"],
        unique=False,
    )

    op.create_table(
        "vignette_labels",
        sa.Column("id", sa.String(length=36), primary_key=True),
        sa.Column("vignette_id", sa.String(length=64), nullable=False),
        sa.Column(
            "clinician_user_id",
            sa.String(length=36),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            nullable=False,
        ),
        sa.Column("chosen_level", sa.String(length=16), nullable=False),
        sa.Column("comment", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint(
            "vignette_id", "clinician_user_id", name="uq_vignette_label_clinician"
        ),
    )
    op.create_index(
        "ix_vignette_labels_vignette_id", "vignette_labels", ["vignette_id"], unique=False
    )
    op.create_index(
        "ix_vignette_labels_clinician_user_id",
        "vignette_labels",
        ["clinician_user_id"],
        unique=False,
    )


def downgrade() -> None:
    """Drop vignette_labels, clinician_feedback, role_allowlist, and added user columns."""
    op.drop_index("ix_vignette_labels_clinician_user_id", table_name="vignette_labels")
    op.drop_index("ix_vignette_labels_vignette_id", table_name="vignette_labels")
    op.drop_table("vignette_labels")

    op.drop_index("ix_clinician_feedback_clinician_user_id", table_name="clinician_feedback")
    op.drop_index("ix_clinician_feedback_triage_session_id", table_name="clinician_feedback")
    op.drop_table("clinician_feedback")

    op.drop_index("ix_role_allowlist_role", table_name="role_allowlist")
    op.drop_index("ix_role_allowlist_email", table_name="role_allowlist")
    op.drop_table("role_allowlist")

    with op.batch_alter_table("users") as batch_op:
        batch_op.drop_index("ix_users_google_sub")
        batch_op.drop_index("ix_users_email")
        batch_op.drop_column("verified_by_admin")
        batch_op.drop_column("council")
        batch_op.drop_column("google_sub")
        batch_op.drop_column("email")
