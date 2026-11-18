"""Application drafts (T3.3)

- `projects.state`: where the application is (ARCHITECTURE §5). Only `draft` (an applicant is filling it in; county staff and agents
  do not see it) and `in_review` (everything else today) exist until T3.6 adds the state machine. Existing applications were made
  by staff and are being reviewed, so they become `in_review`.
- `projects.updated_at`: last change (autosave), for "My applications".
- `projects.draft_step`: the wizard step the applicant was on, so a draft resumes where it stopped.

Revision ID: b5f9c2d84e17
Revises: a8c3e5b17d94
"""
import sqlalchemy as sa
from alembic import op

revision = "b5f9c2d84e17"
down_revision = "a8c3e5b17d94"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("state", sa.String(20), nullable=False, server_default="in_review"))
    op.alter_column("projects", "state", server_default=None)
    op.create_check_constraint("ck_projects_state", "projects", "state IN ('draft', 'in_review')")
    op.create_index("ix_projects_state", "projects", ["state"])
    op.add_column("projects", sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True))
    op.execute("UPDATE projects SET updated_at = created_at")
    op.add_column("projects", sa.Column("draft_step", sa.Integer(), nullable=True))


def downgrade():
    op.drop_column("projects", "draft_step")
    op.drop_column("projects", "updated_at")
    op.drop_index("ix_projects_state", "projects")
    op.drop_constraint("ck_projects_state", "projects")
    op.drop_column("projects", "state")
