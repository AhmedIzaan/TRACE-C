"""Priority on applications (T5.5, I14)

- `projects.priority`: `normal` or `expedited`. A flag on the record that sorts the staff queue; a paid expedite is the county's own policy and is only recorded.

Revision ID: b4d6f8a02c35
Revises: a3c5e7f91b24
"""
import sqlalchemy as sa
from alembic import op

revision = "b4d6f8a02c35"
down_revision = "a3c5e7f91b24"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("priority", sa.String(10), nullable=False, server_default="normal"))
    op.create_check_constraint("ck_projects_priority", "projects", "priority IN ('normal', 'expedited')")


def downgrade():
    op.drop_constraint("ck_projects_priority", "projects")
    op.drop_column("projects", "priority")
