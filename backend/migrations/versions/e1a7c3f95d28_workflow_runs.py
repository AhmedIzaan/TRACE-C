"""Workflow runs and step runs (T5.1, F6, F8, F9)

- `workflow_runs`: one run of a workflow template on one version of an application. It keeps a snapshot of the template's graph (F8: an
  application keeps the workflow it started with, and the template can change without touching it). Status: running | done | failed | cancelled.
- `step_runs`: one row per node of the graph, with its state: pending | queued | running | waiting (a person) | done | failed | skipped,
  the attempts made, the result of a machine step and the error of a failed one.
- `findings.step_run_id`: which step made a finding (null for findings made by the extraction job's own agents step).
Both new tables are county tables: `jurisdiction_id`, row-level security enabled and forced with the standard policy. Runs as the owner.

Revision ID: e1a7c3f95d28
Revises: d4f8b2e61a73
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e1a7c3f95d28"
down_revision = "d4f8b2e61a73"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def rls(table):
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON {table} USING ({SAME}) WITH CHECK ({SAME})")


def upgrade():
    op.create_table(
        "workflow_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("template_key", sa.String(60), nullable=False),
        sa.Column("graph", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(12), nullable=False, server_default="running"),
        sa.Column("started_by", sa.String(36)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("status in ('running', 'done', 'failed', 'cancelled')", name="ck_workflow_runs_status"),
    )
    op.create_index("ix_workflow_runs_jurisdiction_id", "workflow_runs", ["jurisdiction_id"])
    op.create_index("ix_workflow_runs_project_id", "workflow_runs", ["project_id"])
    op.create_index("ix_workflow_runs_version_id", "workflow_runs", ["version_id"])
    # one running run per version: starting another while one runs is refused, also under a race
    op.create_index("uq_workflow_runs_running", "workflow_runs", ["version_id"], unique=True, postgresql_where=sa.text("status = 'running'"))
    op.create_table(
        "step_runs",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("run_id", sa.String(36), sa.ForeignKey("workflow_runs.id", ondelete="CASCADE"), nullable=False),
        sa.Column("node_id", sa.String(60), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("agent", sa.String(60)),
        sa.Column("title", sa.String(200)),
        sa.Column("queue", sa.String(60)),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("result", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("started_at", sa.DateTime(timezone=True)),
        sa.Column("finished_at", sa.DateTime(timezone=True)),
        sa.Column("queued_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("kind in ('agent', 'human')", name="ck_step_runs_kind"),
        sa.CheckConstraint("status in ('pending', 'queued', 'running', 'waiting', 'done', 'failed', 'skipped')", name="ck_step_runs_status"),
    )
    op.create_index("ix_step_runs_jurisdiction_id", "step_runs", ["jurisdiction_id"])
    op.create_index("ix_step_runs_run_node", "step_runs", ["run_id", "node_id"], unique=True)
    op.create_index("ix_step_runs_status", "step_runs", ["status"])
    op.add_column("findings", sa.Column("step_run_id", sa.String(36), sa.ForeignKey("step_runs.id", ondelete="SET NULL"), nullable=True))
    op.create_index("ix_findings_step_run_id", "findings", ["step_run_id"])
    for table in ("workflow_runs", "step_runs"):
        rls(table)
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO fyp_app")


def downgrade():
    op.drop_index("ix_findings_step_run_id", "findings")
    op.drop_column("findings", "step_run_id")
    op.drop_table("step_runs")
    op.drop_table("workflow_runs")
