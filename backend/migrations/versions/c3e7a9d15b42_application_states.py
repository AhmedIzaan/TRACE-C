"""Application states and submission (T3.6).

- `projects.state`: every state in ARCHITECTURE §5 (P3) is allowed; `app.states` says which moves are. `in_review` stays for
  applications made by staff before T3.6.
- `projects.submitted_at` and `projects.certification` ({statement, name, user_id, email, at, ip}, D10): set once, on submit.

Revision ID: c3e7a9d15b42
Revises: b5f9c2d84e17
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c3e7a9d15b42"
down_revision = "b5f9c2d84e17"
branch_labels = None
depends_on = None

STATES = ("draft", "submitted", "processing", "intake", "in_review", "corrections_sent", "resubmitted", "approved",
          "returned", "withdrawn", "expired")


def upgrade():
    op.drop_constraint("ck_projects_state", "projects")
    op.create_check_constraint("ck_projects_state", "projects", "state IN (%s)" % ", ".join(f"'{s}'" for s in STATES))
    op.add_column("projects", sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("projects", sa.Column("certification", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_column("projects", "certification")
    op.drop_column("projects", "submitted_at")
    op.execute("UPDATE projects SET state = 'in_review' WHERE state NOT IN ('draft', 'in_review')")
    op.drop_constraint("ck_projects_state", "projects")
    op.create_check_constraint("ck_projects_state", "projects", "state IN ('draft', 'in_review')")
