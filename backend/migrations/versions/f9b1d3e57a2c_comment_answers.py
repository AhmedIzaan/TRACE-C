"""Applicant answers to comments (T7.2, I6)

`comment_answers`: what the applicant wrote back to one released comment while preparing a corrected set (optional, one per comment, editable until they resubmit).
Staff read it next to the comment in the next round. County table with row-level security enabled and forced; it goes with its comment.

Revision ID: f9b1d3e57a2c
Revises: e8a0c2d46f19
"""
import sqlalchemy as sa
from alembic import op

revision = "f9b1d3e57a2c"
down_revision = "e8a0c2d46f19"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def upgrade():
    op.create_table(
        "comment_answers",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("comment_id", sa.String(36), sa.ForeignKey("comments.id", ondelete="CASCADE"), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("author_id", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_comment_answers_jurisdiction_id", "comment_answers", ["jurisdiction_id"])
    op.create_index("ix_comment_answers_project_id", "comment_answers", ["project_id"])
    op.create_index("uq_comment_answers_comment", "comment_answers", ["comment_id"], unique=True)
    op.execute("ALTER TABLE comment_answers ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE comment_answers FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON comment_answers USING ({SAME}) WITH CHECK ({SAME})")


def downgrade():
    op.drop_table("comment_answers")
