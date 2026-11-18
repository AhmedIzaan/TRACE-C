"""permit types and config versions (T2.1)

- `permit_types`: a kind of permit a county accepts (`key` unique per county, `name`, `active`, `current_version_id`). The app role
  cannot delete one (it is deactivated instead).
- `config_versions`: one version of a permit type's configuration, a `draft` (one per permit type: a partial unique index) or `published`.
  A trigger makes a published row immutable: its content, hash, number, state and ownership cannot change and it cannot be deleted;
  `used_at` may be set once (an application pinned it). `created_by` / `published_by` may become null (a user was deleted: their
  foreign key sets null). The owner may delete published rows only inside a transaction that sets `app.purge_config = 'on'` (test
  clean-up, removing a county); never UPDATE.
- `projects.permit_type_id`, `projects.config_version_id`: the version an application started with (F8); null for existing ones.
Both new tables are county tables: `jurisdiction_id`, row-level security enabled and forced with the standard policy. Runs as the owner.

Revision ID: b2e8f4a61d75
Revises: a1d5c7e93b42
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "b2e8f4a61d75"
down_revision = "a1d5c7e93b42"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def rls(table):
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON {table} USING ({SAME}) WITH CHECK ({SAME})")


def upgrade():
    op.create_table(
        "permit_types",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("key", sa.String(60), nullable=False),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False, server_default=sa.true()),
        sa.Column("current_version_id", sa.String(36)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("key ~ '^[a-z][a-z0-9_]{1,59}$'", name="ck_permit_types_key"),
    )
    op.create_index("ix_permit_types_jurisdiction_id", "permit_types", ["jurisdiction_id"])
    op.create_index("ix_permit_types_key", "permit_types", ["jurisdiction_id", "key"], unique=True)
    op.execute("REVOKE DELETE ON permit_types FROM fyp_app")
    rls("permit_types")

    op.create_table(
        "config_versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("permit_type_id", sa.String(36), sa.ForeignKey("permit_types.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("state", sa.String(10), nullable=False, server_default="draft"),
        sa.Column("content", postgresql.JSONB(), nullable=False),
        sa.Column("content_sha256", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("published_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("state in ('draft', 'published')", name="ck_config_versions_state"),
        sa.CheckConstraint("state = 'draft' OR published_at IS NOT NULL", name="ck_config_versions_published"),
        sa.CheckConstraint("number >= 1", name="ck_config_versions_number"),
    )
    op.create_index("ix_config_versions_jurisdiction_id", "config_versions", ["jurisdiction_id"])
    op.create_index("ix_config_versions_permit_type_id", "config_versions", ["permit_type_id"])
    op.create_index("ix_config_versions_number", "config_versions", ["permit_type_id", "number"], unique=True)
    op.create_index("ix_config_versions_one_draft", "config_versions", ["permit_type_id"], unique=True, postgresql_where=sa.text("state = 'draft'"))
    rls("config_versions")

    op.create_foreign_key("fk_permit_types_current_version", "permit_types", "config_versions", ["current_version_id"], ["id"])

    op.execute("""
        CREATE FUNCTION config_versions_guard() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' THEN
                IF OLD.state = 'published' AND current_setting('app.purge_config', true) IS DISTINCT FROM 'on' THEN
                    RAISE EXCEPTION 'a published config version cannot be deleted' USING ERRCODE = 'insufficient_privilege';
                END IF;
                RETURN OLD;
            END IF;
            IF OLD.state = 'published' THEN
                IF NEW.state IS DISTINCT FROM OLD.state OR NEW.content IS DISTINCT FROM OLD.content
                   OR NEW.content_sha256 IS DISTINCT FROM OLD.content_sha256 OR NEW.number IS DISTINCT FROM OLD.number
                   OR NEW.permit_type_id IS DISTINCT FROM OLD.permit_type_id OR NEW.jurisdiction_id IS DISTINCT FROM OLD.jurisdiction_id
                   OR NEW.created_at IS DISTINCT FROM OLD.created_at OR NEW.published_at IS DISTINCT FROM OLD.published_at
                   OR (NEW.created_by IS DISTINCT FROM OLD.created_by AND NEW.created_by IS NOT NULL)
                   OR (NEW.published_by IS DISTINCT FROM OLD.published_by AND NEW.published_by IS NOT NULL)
                   OR (OLD.used_at IS NOT NULL AND NEW.used_at IS DISTINCT FROM OLD.used_at) THEN
                    RAISE EXCEPTION 'a published config version cannot be changed' USING ERRCODE = 'insufficient_privilege';
                END IF;
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("CREATE TRIGGER config_versions_immutable BEFORE UPDATE OR DELETE ON config_versions FOR EACH ROW EXECUTE FUNCTION config_versions_guard()")

    op.add_column("projects", sa.Column("permit_type_id", sa.String(36), sa.ForeignKey("permit_types.id")))
    op.add_column("projects", sa.Column("config_version_id", sa.String(36), sa.ForeignKey("config_versions.id")))
    op.create_index("ix_projects_permit_type_id", "projects", ["permit_type_id"])
    op.create_index("ix_projects_config_version_id", "projects", ["config_version_id"])


def downgrade():
    op.drop_index("ix_projects_config_version_id", "projects")
    op.drop_index("ix_projects_permit_type_id", "projects")
    op.drop_column("projects", "config_version_id")
    op.drop_column("projects", "permit_type_id")
    op.execute("ALTER TABLE permit_types DROP CONSTRAINT fk_permit_types_current_version")
    op.execute("DROP TABLE config_versions")
    op.execute("DROP FUNCTION config_versions_guard()")
    op.execute("DROP TABLE permit_types")
