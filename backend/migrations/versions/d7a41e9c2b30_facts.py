"""facts: typed design values with their quote (step 5)

Revision ID: d7a41e9c2b30
Revises: c52d8f3b1e07
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d7a41e9c2b30"
down_revision = "c52d8f3b1e07"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "facts",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("document_id", sa.String(36), sa.ForeignKey("documents.id", ondelete="CASCADE"), index=True),
        sa.Column("page_id", sa.String(36), sa.ForeignKey("pages.id", ondelete="CASCADE"), nullable=False, index=True),
        sa.Column("topic", sa.String(40), nullable=False, index=True),
        sa.Column("value_text", sa.Text(), nullable=False),
        sa.Column("value_num", sa.Float()),
        sa.Column("unit", sa.String(20)),
        sa.Column("condition", sa.Text()),
        sa.Column("quote", sa.Text(), nullable=False),
        sa.Column("box", postgresql.JSONB()),
        sa.Column("source", sa.String(12), nullable=False),
        sa.Column("ok", sa.Boolean(), nullable=False, server_default=sa.false()),
        sa.Column("info", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("step", sa.String(20), nullable=False),
    )


def downgrade():
    op.drop_table("facts")
