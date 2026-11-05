"""statements.info: how a note was read (e.g. label inferred from layout)

Revision ID: c52d8f3b1e07
Revises: b41c7e2a9d10
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c52d8f3b1e07"
down_revision = "b41c7e2a9d10"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("statements", sa.Column("info", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))
    op.add_column("links", sa.Column("info", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")))


def downgrade():
    op.drop_column("links", "info")
    op.drop_column("statements", "info")
