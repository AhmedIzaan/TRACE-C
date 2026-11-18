"""Comment templates (T6.7, I2)

`comment_templates`: a county's standard comments, each with a title, the wording, and optionally the code section it is about (code, section). Used when a reviewer picks one for a comment, and
when "make comment" starts from a finding that cites the same code section (the county's wording is used instead of the checker's). Archived, not deleted, so old comments keep their source.
County table with row-level security enabled and forced.

Revision ID: d4f6b8c03e59
Revises: c3e5a7b92d48
"""
import sqlalchemy as sa
from alembic import op

revision = "d4f6b8c03e59"
down_revision = "c3e5a7b92d48"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def upgrade():
    op.create_table(
        "comment_templates",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("code", sa.String(20)),
        sa.Column("section", sa.String(40)),
        sa.Column("created_by", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("archived_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_comment_templates_jurisdiction_id", "comment_templates", ["jurisdiction_id"])
    op.create_index("ix_comment_templates_section", "comment_templates", ["jurisdiction_id", "code", "section"])
    op.execute("ALTER TABLE comment_templates ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE comment_templates FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON comment_templates USING ({SAME}) WITH CHECK ({SAME})")


def downgrade():
    op.drop_table("comment_templates")
