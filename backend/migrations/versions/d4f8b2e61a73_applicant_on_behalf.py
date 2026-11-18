"""Applications staff create for an applicant (T3.8, A9).

`projects.applicant_name` and `projects.applicant_email`: who the application is for when staff created it and the applicant has no
account yet. When someone with a verified account under that email opens their applications, the application becomes theirs
(`app/applications.py: claim`).

Revision ID: d4f8b2e61a73
Revises: c3e7a9d15b42
"""
import sqlalchemy as sa
from alembic import op

revision = "d4f8b2e61a73"
down_revision = "c3e7a9d15b42"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("applicant_name", sa.String(200), nullable=True))
    op.add_column("projects", sa.Column("applicant_email", sa.String(254), nullable=True))
    op.create_index("ix_projects_applicant_email", "projects", [sa.text("lower(applicant_email)")], postgresql_where=sa.text("owner_user_id IS NULL AND applicant_email IS NOT NULL"))


def downgrade():
    op.drop_index("ix_projects_applicant_email", "projects")
    op.drop_column("projects", "applicant_email")
    op.drop_column("projects", "applicant_name")
