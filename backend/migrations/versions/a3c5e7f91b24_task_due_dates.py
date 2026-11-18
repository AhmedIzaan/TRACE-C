"""Due dates on tasks (T5.4, I9)

- `step_runs.due_on`: the date a person's step is due, set when it starts waiting, from the county's review due days (settings `due_days`: the permit
  type's own, else the county's default; business days skip weekends and the county's holidays). Null when the county set none.
- `step_runs.overdue_noted_at`: when the scheduler noticed it was overdue and wrote `task.overdue` (once per task).

Revision ID: a3c5e7f91b24
Revises: f2b8d4a60e91
"""
import sqlalchemy as sa
from alembic import op

revision = "a3c5e7f91b24"
down_revision = "f2b8d4a60e91"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("step_runs", sa.Column("due_on", sa.Date(), nullable=True))
    op.add_column("step_runs", sa.Column("overdue_noted_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_step_runs_due_on", "step_runs", ["due_on"], postgresql_where=sa.text("status = 'waiting'"))


def downgrade():
    op.drop_index("ix_step_runs_due_on", "step_runs")
    op.drop_column("step_runs", "overdue_noted_at")
    op.drop_column("step_runs", "due_on")
