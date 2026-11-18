"""activity: the append-only activity log (T1.7)

A county table (`jurisdiction_id`, row-level security like the others). Append-only in the database: the app role gets
SELECT and INSERT only, and a trigger refuses UPDATE, DELETE and TRUNCATE for everyone (the owner may DELETE only inside a
transaction that sets `app.purge_activity = 'on'`: retention purges and test clean-up). `project_id`, `version_id` and
`actor_user_id` have no foreign keys: the log outlives the rows it names. Runs as the table owner.

Revision ID: c3e7a9b15d28
Revises: b8c4d2e6f913
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c3e7a9b15d28"
down_revision = "b8c4d2e6f913"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def upgrade():
    op.create_table(
        "activity",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("project_id", sa.String(36)),
        sa.Column("version_id", sa.String(36)),
        sa.Column("actor_user_id", sa.String(36)),
        sa.Column("actor_kind", sa.String(10), nullable=False),
        sa.Column("event", sa.String(60), nullable=False),
        sa.Column("target_type", sa.String(30)),
        sa.Column("target_id", sa.String(36)),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("actor_kind in ('user', 'system', 'support')", name="ck_activity_actor_kind"),
        sa.CheckConstraint("actor_kind = 'system' OR actor_user_id IS NOT NULL", name="ck_activity_actor"),
    )
    op.create_index("ix_activity_jurisdiction_id", "activity", ["jurisdiction_id"])
    op.create_index("ix_activity_project_created", "activity", ["jurisdiction_id", "project_id", "created_at"])
    op.execute("REVOKE ALL ON activity FROM fyp_app")
    op.execute("GRANT SELECT, INSERT ON activity TO fyp_app")
    op.execute("ALTER TABLE activity ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE activity FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON activity USING ({SAME}) WITH CHECK ({SAME})")
    op.execute("""
        CREATE FUNCTION activity_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND current_setting('app.purge_activity', true) = 'on' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'activity is append-only: % refused', TG_OP USING ERRCODE = 'insufficient_privilege';
        END $$""")
    op.execute("CREATE TRIGGER activity_no_change BEFORE UPDATE OR DELETE ON activity FOR EACH ROW EXECUTE FUNCTION activity_append_only()")
    op.execute("CREATE TRIGGER activity_no_truncate BEFORE TRUNCATE ON activity FOR EACH STATEMENT EXECUTE FUNCTION activity_append_only()")


def downgrade():
    op.execute("DROP TABLE activity")
    op.execute("DROP FUNCTION activity_append_only()")
