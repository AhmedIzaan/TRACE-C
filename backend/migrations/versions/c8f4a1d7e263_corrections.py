"""corrections: reviewer fixes to extracted values (docs/ARCHITECTURE.md §4)

Revision ID: c8f4a1d7e263
Revises: b3d6e9f20a17
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c8f4a1d7e263"
down_revision = "b3d6e9f20a17"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "corrections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("target", sa.String(30), nullable=False),
        sa.Column("row_id", sa.String(36), nullable=False),
        sa.Column("match_key", postgresql.JSONB(), nullable=False),
        sa.Column("field", sa.String(60), nullable=False),
        sa.Column("old_value", postgresql.JSONB()),
        sa.Column("new_value", postgresql.JSONB()),
        sa.Column("who", sa.String(200), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_corrections_project_id", "corrections", ["project_id"])
    op.create_index("ix_corrections_version_id", "corrections", ["version_id"])


def downgrade():
    op.drop_table("corrections")
