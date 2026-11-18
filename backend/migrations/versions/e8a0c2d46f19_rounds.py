"""Rounds and release (T6.5, I4, P4)

`rounds`: one row when the lead releases a review round: which application and version it reviewed, the round number (the version number until resubmission, T7.2, says otherwise),
who released it and when, and how many comments went to the applicant. A round is released once; the comments of it get `released_at` in the same transaction and the application moves to
`corrections_sent`. County table with row-level security enabled and forced.

Revision ID: e8a0c2d46f19
Revises: d6f8b0c24e57
"""
import sqlalchemy as sa
from alembic import op

revision = "e8a0c2d46f19"
down_revision = "d6f8b0c24e57"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def upgrade():
    op.create_table(
        "rounds",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("released_by", sa.String(36), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("comment_count", sa.Integer(), nullable=False),
    )
    op.create_index("ix_rounds_jurisdiction_id", "rounds", ["jurisdiction_id"])
    op.create_index("uq_rounds_project_number", "rounds", ["project_id", "number"], unique=True)
    op.execute("ALTER TABLE rounds ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE rounds FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON rounds USING ({SAME}) WITH CHECK ({SAME})")


def downgrade():
    op.drop_table("rounds")
