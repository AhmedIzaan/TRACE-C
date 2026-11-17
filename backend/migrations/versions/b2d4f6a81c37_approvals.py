"""Approval and the stamped copy (T7.5, I8, P10, D12)

`approvals`: one row per approved application: who approved, when, the stamp text, and the stamped copies of the drawing sets of the version that was approved (name, slot,
stored key, hash, pages). The originals are never changed (a stamped copy is a new stored object), so an engineer's digital signature stays valid on the original. An approved
application is locked (state `approved` has no moves, and the review screens refuse changes). County table with row-level security enabled and forced; one approval per application.

Revision ID: b2d4f6a81c37
Revises: a1c3e5f79b2d
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b2d4f6a81c37"
down_revision = "a1c3e5f79b2d"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def upgrade():
    op.create_table(
        "approvals",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("approved_by", sa.String(36), nullable=False),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("stamp", postgresql.JSONB(), nullable=False),
        sa.Column("files", postgresql.JSONB(), nullable=False, server_default="[]"),
    )
    op.create_index("ix_approvals_jurisdiction_id", "approvals", ["jurisdiction_id"])
    op.create_index("uq_approvals_project", "approvals", ["project_id"], unique=True)
    op.execute("ALTER TABLE approvals ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE approvals FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON approvals USING ({SAME}) WITH CHECK ({SAME})")


def downgrade():
    op.drop_table("approvals")
