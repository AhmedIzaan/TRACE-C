"""platform root, platform audit log, support grants (T1.4)

- `users.is_platform_root`: set only by `scripts/make_root.py` as the owner. `fyp_app` loses its table-wide INSERT and UPDATE on
  `users` and gets them per column, without this one, so no API can set it.
- `platform_events`: the platform audit log, append-only like `activity` (INSERT and SELECT for `fyp_app`; a trigger refuses
  UPDATE, DELETE and TRUNCATE; the owner may DELETE only with `app.purge_platform_events = 'on'`). No jurisdiction, no RLS.
- `support_grants`: a county table (RLS forced): the county gives a platform root time-limited read access (at most 72 h).
  `fyp_app` may insert and set `revoked_at`. A trigger accepts only platform roots as grantees.
- `activity.actor_kind` also allows `platform` (the platform root's own acts in a county, e.g. inviting its first admin).
- SECURITY DEFINER functions, because `fyp_app` cannot write `jurisdictions` or read across counties:
  `platform_usage(user_id)` returns counts per county (no content), `platform_create_jurisdiction`, `platform_update_jurisdiction`.
  The API calls them only for a platform root.
Runs as the table owner.

Revision ID: f6a3d1b8e259
Revises: d9b4f2a61c37
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "f6a3d1b8e259"
down_revision = "d9b4f2a61c37"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"
USER_COLUMNS = "id, email, name, password_hash, email_verified_at, disabled_at, created_at"
USER_UPDATE = "email, name, password_hash, email_verified_at, disabled_at"


def upgrade():
    # --- platform root flag ---
    op.add_column("users", sa.Column("is_platform_root", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.execute("REVOKE INSERT, UPDATE ON users FROM fyp_app")
    op.execute(f"GRANT INSERT ({USER_COLUMNS}), UPDATE ({USER_UPDATE}) ON users TO fyp_app")

    # --- platform audit log ---
    op.create_table(
        "platform_events",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("actor_user_id", sa.String(36)),
        sa.Column("event", sa.String(60), nullable=False),
        sa.Column("target", sa.String(100)),
        sa.Column("payload", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("ip", sa.String(45)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_platform_events_created", "platform_events", ["created_at"])
    op.create_index("ix_platform_events_actor", "platform_events", ["actor_user_id"])
    op.execute("REVOKE ALL ON platform_events FROM fyp_app")
    op.execute("GRANT SELECT, INSERT ON platform_events TO fyp_app")
    op.execute("""
        CREATE FUNCTION platform_events_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND current_setting('app.purge_platform_events', true) = 'on' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'platform_events is append-only: % refused', TG_OP USING ERRCODE = 'insufficient_privilege';
        END $$""")
    op.execute("CREATE TRIGGER platform_events_no_change BEFORE UPDATE OR DELETE ON platform_events FOR EACH ROW EXECUTE FUNCTION platform_events_append_only()")
    op.execute("CREATE TRIGGER platform_events_no_truncate BEFORE TRUNCATE ON platform_events FOR EACH STATEMENT EXECUTE FUNCTION platform_events_append_only()")

    # --- activity: the platform as an actor ---
    op.drop_constraint("ck_activity_actor_kind", "activity")
    op.create_check_constraint("ck_activity_actor_kind", "activity", "actor_kind in ('user', 'system', 'support', 'platform')")

    # --- support grants ---
    op.create_table(
        "support_grants",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("grantee_user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("granted_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("reason", sa.String(500), nullable=False),
        sa.Column("starts_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("ends_at > starts_at AND ends_at <= starts_at + interval '72 hours'", name="ck_support_grants_window"),
        sa.CheckConstraint("length(reason) > 0", name="ck_support_grants_reason"),
    )
    op.create_index("ix_support_grants_jurisdiction_id", "support_grants", ["jurisdiction_id"])
    op.create_index("ix_support_grants_grantee_user_id", "support_grants", ["grantee_user_id"])
    op.execute("REVOKE ALL ON support_grants FROM fyp_app")
    op.execute("GRANT SELECT, INSERT ON support_grants TO fyp_app")
    op.execute("GRANT UPDATE (revoked_at) ON support_grants TO fyp_app")
    op.execute("ALTER TABLE support_grants ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE support_grants FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON support_grants USING ({SAME}) WITH CHECK ({SAME})")
    op.execute("""
        CREATE FUNCTION support_grant_to_root() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF NOT EXISTS (SELECT 1 FROM users WHERE id = NEW.grantee_user_id AND is_platform_root AND disabled_at IS NULL) THEN
                RAISE EXCEPTION 'a support grant goes to a platform root account only' USING ERRCODE = 'check_violation';
            END IF;
            RETURN NEW;
        END $$""")
    op.execute("CREATE TRIGGER support_grants_grantee_root BEFORE INSERT ON support_grants FOR EACH ROW EXECUTE FUNCTION support_grant_to_root()")

    # --- platform functions (SECURITY DEFINER: counts across counties, and writes to `jurisdictions`) ---
    op.execute("""
        CREATE FUNCTION platform_usage(root_id text) RETURNS TABLE (
            county_id text, slug text, name text, state text, created_at timestamptz,
            members bigint, admins bigint, projects bigint, versions bigint, files bigint, pages bigint, findings bigint,
            llm_calls bigint, llm_tokens_in bigint, llm_tokens_out bigint,
            active_grants bigint, my_grant_until timestamptz, last_activity timestamptz)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
        $$ SELECT j.id, j.slug, j.name, j.state, j.created_at,
              (SELECT count(*) FROM memberships m WHERE m.jurisdiction_id = j.id AND m.ended_at IS NULL),
              (SELECT count(*) FROM memberships m WHERE m.jurisdiction_id = j.id AND m.ended_at IS NULL AND m.role = 'county_admin'),
              (SELECT count(*) FROM projects p WHERE p.jurisdiction_id = j.id),
              (SELECT count(*) FROM versions v WHERE v.jurisdiction_id = j.id),
              (SELECT count(*) FROM files f WHERE f.jurisdiction_id = j.id),
              (SELECT count(*) FROM pages g WHERE g.jurisdiction_id = j.id),
              (SELECT count(*) FROM findings n WHERE n.jurisdiction_id = j.id),
              (SELECT count(*) FROM llm_calls c WHERE c.jurisdiction_id = j.id AND NOT c.cache_hit),
              (SELECT coalesce(sum(c.tokens_in), 0) FROM llm_calls c WHERE c.jurisdiction_id = j.id AND NOT c.cache_hit),
              (SELECT coalesce(sum(c.tokens_out), 0) FROM llm_calls c WHERE c.jurisdiction_id = j.id AND NOT c.cache_hit),
              (SELECT count(*) FROM support_grants s WHERE s.jurisdiction_id = j.id AND s.revoked_at IS NULL
                   AND s.starts_at <= now() AND s.ends_at > now()),
              (SELECT max(s.ends_at) FROM support_grants s WHERE s.jurisdiction_id = j.id AND s.grantee_user_id = root_id
                   AND s.revoked_at IS NULL AND s.starts_at <= now() AND s.ends_at > now()),
              (SELECT max(a.created_at) FROM activity a WHERE a.jurisdiction_id = j.id)
           FROM jurisdictions j ORDER BY j.created_at, j.slug $$""")
    op.execute("""
        CREATE FUNCTION platform_create_jurisdiction(new_slug text, new_name text, new_state text) RETURNS text
        LANGUAGE sql SECURITY DEFINER SET search_path = public AS
        $$ INSERT INTO jurisdictions (id, name, slug, state, settings, adopted_codes)
           VALUES (gen_random_uuid()::text, new_name, new_slug, new_state, '{}', '{}') RETURNING id $$""")
    op.execute("""
        CREATE FUNCTION platform_update_jurisdiction(county text, new_name text, new_state text) RETURNS boolean
        LANGUAGE sql SECURITY DEFINER SET search_path = public AS
        $$ WITH u AS (UPDATE jurisdictions SET name = coalesce(new_name, name), state = coalesce(new_state, state)
                      WHERE id = county RETURNING 1) SELECT EXISTS (SELECT 1 FROM u) $$""")
    for signature in ("platform_usage(text)", "platform_create_jurisdiction(text, text, text)", "platform_update_jurisdiction(text, text, text)"):
        op.execute(f"REVOKE ALL ON FUNCTION {signature} FROM PUBLIC")
        op.execute(f"GRANT EXECUTE ON FUNCTION {signature} TO fyp_app")


def downgrade():
    op.execute("DROP FUNCTION IF EXISTS platform_update_jurisdiction(text, text, text)")
    op.execute("DROP FUNCTION IF EXISTS platform_create_jurisdiction(text, text, text)")
    op.execute("DROP FUNCTION IF EXISTS platform_usage(text)")
    op.execute("DROP TABLE support_grants")
    op.execute("DROP FUNCTION support_grant_to_root()")
    op.execute("SELECT set_config('app.purge_activity', 'on', true)")      # the append-only trigger allows this DELETE only with the setting
    op.execute("DELETE FROM activity WHERE actor_kind = 'platform'")
    op.drop_constraint("ck_activity_actor_kind", "activity")
    op.create_check_constraint("ck_activity_actor_kind", "activity", "actor_kind in ('user', 'system', 'support')")
    op.execute("DROP TABLE platform_events")
    op.execute("DROP FUNCTION platform_events_append_only()")
    op.execute("REVOKE INSERT, UPDATE ON users FROM fyp_app")
    op.execute("GRANT INSERT, UPDATE ON users TO fyp_app")
    op.drop_column("users", "is_platform_root")
