"""Human tasks and queues (T5.2, F4, I12)

- `queue_members`: which staff are in each discipline queue (a queue is a name a human step of a workflow template uses, e.g. `structural`). The
  county admin or a review lead sets them. A queue with no members is open to all county staff (so a county that has not set queues up still works).
- `step_runs.assignee_user_id`, `assigned_at`: who has a waiting human step (a task): picked up by the reviewer, or assigned by a lead. Null: nobody yet.
County table: `jurisdiction_id`, row-level security enabled and forced with the standard policy. Runs as the owner.

Revision ID: f2b8d4a60e91
Revises: e1a7c3f95d28
"""
import sqlalchemy as sa
from alembic import op

revision = "f2b8d4a60e91"
down_revision = "e1a7c3f95d28"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def upgrade():
    op.create_table(
        "queue_members",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("queue", sa.String(60), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_queue_members_jurisdiction_id", "queue_members", ["jurisdiction_id"])
    op.create_index("ix_queue_members_user_id", "queue_members", ["user_id"])
    op.create_index("uq_queue_members", "queue_members", ["jurisdiction_id", "queue", "user_id"], unique=True)
    op.execute("ALTER TABLE queue_members ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE queue_members FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON queue_members USING ({SAME}) WITH CHECK ({SAME})")
    op.add_column("step_runs", sa.Column("assignee_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True))
    op.add_column("step_runs", sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_step_runs_assignee", "step_runs", ["assignee_user_id"])


def downgrade():
    op.drop_index("ix_step_runs_assignee", "step_runs")
    op.drop_column("step_runs", "assigned_at")
    op.drop_column("step_runs", "assignee_user_id")
    op.drop_table("queue_members")
