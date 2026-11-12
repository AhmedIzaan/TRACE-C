"""findings: what agents found in a version (docs/AGENTS.md §3)

Revision ID: b3d6e9f20a17
Revises: a7d2e5c8b901
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b3d6e9f20a17"
down_revision = "a7d2e5c8b901"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "findings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("agent", sa.String(60), nullable=False),
        sa.Column("agent_version", sa.String(20), nullable=False),
        sa.Column("kind", sa.String(60), nullable=False),
        sa.Column("severity", sa.String(10), nullable=False),
        sa.Column("discipline", sa.String(30), nullable=False),
        sa.Column("sentence", sa.Text(), nullable=False),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default=sa.text("'[]'::jsonb")),
        sa.Column("code_ref", postgresql.JSONB()),
        sa.Column("fingerprint", sa.String(40), nullable=False),
        sa.Column("group_key", sa.Text()),
        sa.Column("status", sa.String(12), nullable=False, server_default="suggested"),
        sa.Column("info", postgresql.JSONB(), nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_findings_project_id", "findings", ["project_id"])
    op.create_index("ix_findings_version_id", "findings", ["version_id"])
    op.create_index("ix_findings_fingerprint", "findings", ["fingerprint"])
    op.create_index("ix_findings_version_agent_fingerprint", "findings", ["version_id", "agent", "fingerprint"], unique=True)


def downgrade():
    op.drop_table("findings")
