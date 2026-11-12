"""memberships (user x jurisdiction x role) and projects.owner_user_id (T1.3)

`memberships` is a county table: `jurisdiction_id`, row-level security like the others (T1.1). `projects.owner_user_id` is
the applicant who owns an application (null for projects staff created). Runs as the table owner.

Revision ID: b8c4d2e6f913
Revises: a6f3b92d7e14
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b8c4d2e6f913"
down_revision = "a6f3b92d7e14"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def upgrade():
    op.create_table(
        "memberships",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("limits", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ended_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("role in ('county_admin', 'review_lead', 'reviewer', 'outside_reviewer')", name="ck_memberships_role"),
        sa.CheckConstraint("role = 'outside_reviewer' OR limits = '{}'::jsonb", name="ck_memberships_limits"),
    )
    op.create_index("ix_memberships_jurisdiction_id", "memberships", ["jurisdiction_id"])
    op.create_index("ix_memberships_user_id", "memberships", ["user_id"])
    op.create_index("ix_memberships_active", "memberships", ["user_id", "jurisdiction_id"], unique=True,
                    postgresql_where=sa.text("ended_at IS NULL"))
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON memberships TO fyp_app")
    op.execute("ALTER TABLE memberships ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE memberships FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON memberships USING ({SAME}) WITH CHECK ({SAME})")

    op.add_column("projects", sa.Column("owner_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")))
    op.create_index("ix_projects_owner_user_id", "projects", ["owner_user_id"])


def downgrade():
    op.drop_index("ix_projects_owner_user_id", "projects")
    op.drop_column("projects", "owner_user_id")
    op.drop_table("memberships")
