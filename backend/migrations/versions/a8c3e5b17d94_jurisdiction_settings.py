"""jurisdiction settings, record counters, record numbers (T2.7)

- `jurisdiction_settings`: every save of a county's settings is a new row (`number` 1, 2, ...); the current ones are the highest number. The app
  role has INSERT and SELECT only and a trigger refuses UPDATE, DELETE and TRUNCATE for everyone (the owner may DELETE only inside a
  transaction that sets `app.purge_settings = 'on'`: test clean-up). `created_by` has no foreign key (the history outlives the user).
- `record_counters`: the sequence behind record numbers, one row per county and stem (the number with its sequence left out). The app role
  may INSERT, SELECT and UPDATE (it raises `last_value` under the row lock), never DELETE.
- `projects.record_number`: the county's number for an application, unique in the county (a partial unique index, null allowed).
Both new tables are county tables: `jurisdiction_id`, row-level security enabled and forced with the standard policy. Runs as the owner.

Revision ID: a8c3e5b17d94
Revises: d6f2a8c41b95
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a8c3e5b17d94"
down_revision = "d6f2a8c41b95"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def rls(table):
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON {table} USING ({SAME}) WITH CHECK ({SAME})")


def upgrade():
    op.create_table(
        "jurisdiction_settings",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("changed", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("created_by", sa.String(36)),
        sa.Column("actor_kind", sa.String(10), nullable=False, server_default="user"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("actor_kind in ('user', 'platform')", name="ck_jurisdiction_settings_actor_kind"),
        sa.CheckConstraint("number >= 1", name="ck_jurisdiction_settings_number"),
    )
    op.create_index("ix_jurisdiction_settings_jurisdiction_id", "jurisdiction_settings", ["jurisdiction_id"])
    op.create_index("ix_jurisdiction_settings_number", "jurisdiction_settings", ["jurisdiction_id", "number"], unique=True)
    op.execute("REVOKE ALL ON jurisdiction_settings FROM fyp_app")
    op.execute("GRANT SELECT, INSERT ON jurisdiction_settings TO fyp_app")
    rls("jurisdiction_settings")
    op.execute("""
        CREATE FUNCTION jurisdiction_settings_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND current_setting('app.purge_settings', true) = 'on' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'jurisdiction settings are append-only: % refused', TG_OP USING ERRCODE = 'insufficient_privilege';
        END $$""")
    op.execute("CREATE TRIGGER jurisdiction_settings_no_change BEFORE UPDATE OR DELETE ON jurisdiction_settings FOR EACH ROW "
               "EXECUTE FUNCTION jurisdiction_settings_append_only()")
    op.execute("CREATE TRIGGER jurisdiction_settings_no_truncate BEFORE TRUNCATE ON jurisdiction_settings FOR EACH STATEMENT "
               "EXECUTE FUNCTION jurisdiction_settings_append_only()")

    op.create_table(
        "record_counters",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("stem", sa.String(60), nullable=False),
        sa.Column("last_value", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_record_counters_jurisdiction_id", "record_counters", ["jurisdiction_id"])
    op.create_index("ix_record_counters_stem", "record_counters", ["jurisdiction_id", "stem"], unique=True)
    op.execute("REVOKE ALL ON record_counters FROM fyp_app")
    op.execute("GRANT SELECT, INSERT, UPDATE ON record_counters TO fyp_app")
    rls("record_counters")

    op.add_column("projects", sa.Column("record_number", sa.String(40)))
    op.create_index("ix_projects_record_number", "projects", ["jurisdiction_id", "record_number"], unique=True,
                    postgresql_where=sa.text("record_number IS NOT NULL"))


def downgrade():
    op.drop_index("ix_projects_record_number", "projects")
    op.drop_column("projects", "record_number")
    op.execute("DROP TABLE record_counters")
    op.execute("DROP TABLE jurisdiction_settings")
    op.execute("DROP FUNCTION jurisdiction_settings_append_only()")
