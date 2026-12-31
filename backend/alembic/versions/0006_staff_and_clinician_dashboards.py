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


def _inspector() -> sa.Inspector | None:
    try:
        return sa.inspect(op.get_bind())
    except sa.exc.NoInspectionAvailable:
        return None


def upgrade() -> None:
    """Create staff allowlist, clinician feedback, vignette label tables and extend users idempotently."""
    insp = _inspector()
    if insp is None:
        user_cols: set[str] = set()
        user_idxs: set[str] = set()
    else:
        user_cols = {c["name"] for c in insp.get_columns("users")}
        user_idxs = {i["name"] for i in insp.get_indexes("users")}
    with op.batch_alter_table("users") as batch_op:
        if "email" not in user_cols:
            batch_op.add_column(sa.Column("email", sa.String(length=255), nullable=True))
        if "google_sub" not in user_cols:
            batch_op.add_column(sa.Column("google_sub", sa.String(length=128), nullable=True))
        if "council" not in user_cols:
            batch_op.add_column(sa.Column("council", sa.String(length=120), nullable=True))
        if "verified_by_admin" not in user_cols:
            batch_op.add_column(
                sa.Column("verified_by_admin", sa.Boolean(), nullable=False, server_default=sa.false())
            )
        if "ix_users_email" not in user_idxs:
            batch_op.create_index("ix_users_email", ["email"], unique=True)
        if "ix_users_google_sub" not in user_idxs:
            batch_op.create_index("ix_users_google_sub", ["google_sub"], unique=True)

    if insp is None or not insp.has_table("role_allowlist"):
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
    ra_idxs = {i["name"] for i in insp.get_indexes("role_allowlist")} if (insp is not None and insp.has_table("role_allowlist")) else set()
    if "ix_role_allowlist_email" not in ra_idxs:
        op.create_index("ix_role_allowlist_email", "role_allowlist", ["email"], unique=True)
    if "ix_role_allowlist_role" not in ra_idxs:
        op.create_index("ix_role_allowlist_role", "role_allowlist", ["role"], unique=False)

    if insp is None or not insp.has_table("clinician_feedback"):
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
    cf_idxs = {i["name"] for i in insp.get_indexes("clinician_feedback")} if (insp is not None and insp.has_table("clinician_feedback")) else set()
    if "ix_clinician_feedback_triage_session_id" not in cf_idxs:
        op.create_index(
            "ix_clinician_feedback_triage_session_id",
            "clinician_feedback",
            ["triage_session_id"],
            unique=False,
        )
    if "ix_clinician_feedback_clinician_user_id" not in cf_idxs:
        op.create_index(
            "ix_clinician_feedback_clinician_user_id",
            "clinician_feedback",
            ["clinician_user_id"],
            unique=False,
        )

    if insp is None or not insp.has_table("vignette_labels"):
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
    vl_idxs = {i["name"] for i in insp.get_indexes("vignette_labels")} if (insp is not None and insp.has_table("vignette_labels")) else set()
    if "ix_vignette_labels_vignette_id" not in vl_idxs:
        op.create_index(
            "ix_vignette_labels_vignette_id", "vignette_labels", ["vignette_id"], unique=False
        )
    if "ix_vignette_labels_clinician_user_id" not in vl_idxs:
        op.create_index(
            "ix_vignette_labels_clinician_user_id",
            "vignette_labels",
            ["clinician_user_id"],
            unique=False,
        )


def downgrade() -> None:
    """Drop vignette_labels, clinician_feedback, role_allowlist, and added user columns idempotently."""
    insp = _inspector()
    if insp is None:
        return

    if insp.has_table("vignette_labels"):
        vl_idxs = {i["name"] for i in insp.get_indexes("vignette_labels")}
        if "ix_vignette_labels_clinician_user_id" in vl_idxs:
            op.drop_index("ix_vignette_labels_clinician_user_id", table_name="vignette_labels")
        if "ix_vignette_labels_vignette_id" in vl_idxs:
            op.drop_index("ix_vignette_labels_vignette_id", table_name="vignette_labels")
        op.drop_table("vignette_labels")

    if insp.has_table("clinician_feedback"):
        cf_idxs = {i["name"] for i in insp.get_indexes("clinician_feedback")}
        if "ix_clinician_feedback_clinician_user_id" in cf_idxs:
            op.drop_index("ix_clinician_feedback_clinician_user_id", table_name="clinician_feedback")
        if "ix_clinician_feedback_triage_session_id" in cf_idxs:
            op.drop_index("ix_clinician_feedback_triage_session_id", table_name="clinician_feedback")
        op.drop_table("clinician_feedback")

    if insp.has_table("role_allowlist"):
        ra_idxs = {i["name"] for i in insp.get_indexes("role_allowlist")}
        if "ix_role_allowlist_role" in ra_idxs:
            op.drop_index("ix_role_allowlist_role", table_name="role_allowlist")
        if "ix_role_allowlist_email" in ra_idxs:
            op.drop_index("ix_role_allowlist_email", table_name="role_allowlist")
        op.drop_table("role_allowlist")

    if insp.has_table("users"):
        user_cols = {c["name"] for c in insp.get_columns("users")}
        user_idxs = {i["name"] for i in insp.get_indexes("users")}
        with op.batch_alter_table("users") as batch_op:
            if "ix_users_google_sub" in user_idxs:
                batch_op.drop_index("ix_users_google_sub")
            if "ix_users_email" in user_idxs:
                batch_op.drop_index("ix_users_email")
            for col in ("verified_by_admin", "council", "google_sub", "email"):
                if col in user_cols:
                    batch_op.drop_column(col)
