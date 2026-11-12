"""jurisdictions, jurisdiction_id on every table, the fyp_app role and row-level security (docs/ARCHITECTURE.md §7)

Existing rows go to the "Demo County" jurisdiction (slug `demo`). Runs as the table owner (MIGRATION_DATABASE_URL).
The password of the app login role comes from the environment (APP_DB_PASSWORD).

Revision ID: d4e1a7c93b58
Revises: a9c3e5f17b42
"""
import os
import uuid

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d4e1a7c93b58"
down_revision = "a9c3e5f17b42"
branch_labels = None
depends_on = None

APP_ROLE = "fyp_app"
# Every table that belongs to one jurisdiction (all but `jurisdictions`).
TABLES = ["projects", "versions", "files", "jobs", "llm_calls", "pages", "blocks", "documents", "sheets", "regions",
          "sections", "tables", "statements", "links", "facts", "findings", "corrections"]
SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def upgrade():
    op.create_table(
        "jurisdictions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("name", sa.String(200), nullable=False),
        sa.Column("slug", sa.String(60), nullable=False, unique=True),
        sa.Column("state", sa.String(2)),
        sa.Column("settings", postgresql.JSONB(), nullable=False),
        sa.Column("adopted_codes", postgresql.JSONB(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    demo = str(uuid.uuid4())
    op.get_bind().execute(sa.text("INSERT INTO jurisdictions (id, name, slug, settings, adopted_codes) "
                                  "VALUES (:id, 'Demo County', 'demo', '{}', '{}')"), {"id": demo})

    for table in TABLES:
        op.add_column(table, sa.Column("jurisdiction_id", sa.String(36), nullable=True))
        op.get_bind().execute(sa.text(f"UPDATE {table} SET jurisdiction_id = :j"), {"j": demo})
        op.alter_column(table, "jurisdiction_id", nullable=False)
        op.create_foreign_key(f"fk_{table}_jurisdiction_id", table, "jurisdictions", ["jurisdiction_id"], ["id"])
        op.create_index(f"ix_{table}_jurisdiction_id", table, ["jurisdiction_id"])

    # The app role: login, not owner, not superuser, no BYPASSRLS.
    password = os.environ.get("APP_DB_PASSWORD")
    if not password:
        raise RuntimeError("Set APP_DB_PASSWORD (the password of the fyp_app login role)")
    literal = "'" + password.replace("'", "''") + "'"
    exists = op.get_bind().execute(sa.text("SELECT 1 FROM pg_roles WHERE rolname = :r"), {"r": APP_ROLE}).scalar()
    verb = "ALTER" if exists else "CREATE"
    op.execute(f"{verb} ROLE {APP_ROLE} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS PASSWORD {literal}")
    op.execute(f"GRANT USAGE ON SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO {APP_ROLE}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {APP_ROLE}")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {APP_ROLE}")
    op.execute(f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {APP_ROLE}")
    op.execute(f"REVOKE INSERT, UPDATE, DELETE ON jurisdictions FROM {APP_ROLE}")   # read only; root admin comes in T1.4
    op.execute(f"REVOKE ALL ON alembic_version FROM {APP_ROLE}")

    # Row-level security: no variable, no rows. FORCE makes it apply to the owner too (a superuser, such as the dev
    # `fyp`, still bypasses it: migrations and backups rely on that; a non-superuser owner needs BYPASSRLS for pg_dump).
    for table in TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(f"CREATE POLICY jurisdiction_isolation ON {table} USING ({SAME}) WITH CHECK ({SAME})")

    # Stored files are shared by content hash across all jurisdictions, so "is another file using this hash?" must see
    # every jurisdiction. This one yes/no answer runs as the owner and returns no row data.
    op.execute(f"""
        CREATE FUNCTION file_hash_in_use(hash text, except_id text) RETURNS boolean
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
        $$ SELECT EXISTS (SELECT 1 FROM files WHERE sha256 = hash AND id <> except_id) $$""")
    op.execute("REVOKE ALL ON FUNCTION file_hash_in_use(text, text) FROM PUBLIC")
    op.execute(f"GRANT EXECUTE ON FUNCTION file_hash_in_use(text, text) TO {APP_ROLE}")


def downgrade():
    op.execute("DROP FUNCTION IF EXISTS file_hash_in_use(text, text)")
    for table in TABLES:
        op.execute(f"DROP POLICY IF EXISTS jurisdiction_isolation ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.drop_index(f"ix_{table}_jurisdiction_id", table)
        op.drop_constraint(f"fk_{table}_jurisdiction_id", table, type_="foreignkey")
        op.drop_column(table, "jurisdiction_id")
    op.drop_table("jurisdictions")
    # The fyp_app role stays (roles belong to the whole server); its table grants stay harmlessly.
