"""Workflow test runs (T11.5, F12)

- `workflow_tests`: a test of a permit type's working-copy workflow on one application. Side-effect free: the outcome of every step is
  kept in `result`; nothing is written to findings, workflow runs, step runs or the outbox. One running test per permit type.
A county table: `jurisdiction_id`, row-level security enabled and forced with the standard policy. Runs as the owner.

Revision ID: b7e3c9d14a52
Revises: a4d2f7c81e36
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b7e3c9d14a52"
down_revision = "a4d2f7c81e36"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def upgrade():
    op.create_table(
        "workflow_tests",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("permit_type_id", sa.String(36), sa.ForeignKey("permit_types.id", ondelete="CASCADE"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("graph", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="running"),
        sa.Column("result", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("error", sa.Text()),
        sa.Column("started_by", sa.String(36)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status in ('running', 'done', 'failed')", name="ck_workflow_tests_status"),
    )
    op.create_index("ix_workflow_tests_jurisdiction_id", "workflow_tests", ["jurisdiction_id"])
    op.create_index("ix_workflow_tests_permit_type_id", "workflow_tests", ["permit_type_id"])
    op.create_index("ix_workflow_tests_project_id", "workflow_tests", ["project_id"])
    op.create_index("uq_workflow_tests_running", "workflow_tests", ["permit_type_id"], unique=True,
                    postgresql_where=sa.text("status = 'running'"))
    op.execute("ALTER TABLE workflow_tests ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE workflow_tests FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON workflow_tests USING ({SAME}) WITH CHECK ({SAME})")
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON workflow_tests TO fyp_app")


def downgrade():
    op.drop_table("workflow_tests")
