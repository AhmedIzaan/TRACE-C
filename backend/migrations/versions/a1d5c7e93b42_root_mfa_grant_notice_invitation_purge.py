"""root two-factor, grant-expiry notice, invitation purge (T1.8)

- `sessions.mfa_at`: when the session passed the second factor.
- `user_mfa`: a platform root's TOTP secret (encrypted by the app), pending until confirmed, and the last accepted 30-second step.
  `mfa_recovery_codes`: the sha256 of each one-time recovery code. Both are platform tables (no jurisdiction). `fyp_app` may
  SELECT, INSERT and UPDATE only the columns enrolment and verification change, and has no DELETE: turning MFA off is
  `scripts/make_root.py --reset-mfa`, run as the owner.
- `support_grants.expiry_notice_sent_at`: set by the scheduler when the "ending soon" mail is queued (once per grant);
  `fyp_app` may UPDATE that column (besides `revoked_at`).
- `purge_invitations(keep_days)`: SECURITY DEFINER, because `fyp_app` has no DELETE on `invitations` and the rows are in every county.
  It deletes only invitations that were accepted, revoked, or ran out more than `keep_days` ago (at least 7), county by county (it
  sets `app.jurisdiction` itself, so it works whether or not the owner bypasses row-level security), and returns how many.
The `users` table is not touched: the second factor lives in its own tables, so the per-column grants on `users` stay as they were.
Runs as the table owner.

Revision ID: a1d5c7e93b42
Revises: f6a3d1b8e259
"""
import sqlalchemy as sa
from alembic import op

revision = "a1d5c7e93b42"
down_revision = "f6a3d1b8e259"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("sessions", sa.Column("mfa_at", sa.DateTime(timezone=True)))

    op.create_table(
        "user_mfa",
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("secret_enc", sa.String(300), nullable=False),
        sa.Column("enabled_at", sa.DateTime(timezone=True)),
        sa.Column("last_step", sa.BigInteger(), nullable=False, server_default="0"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.execute("REVOKE ALL ON user_mfa FROM fyp_app")
    op.execute("GRANT SELECT, INSERT ON user_mfa TO fyp_app")
    op.execute("GRANT UPDATE (secret_enc, enabled_at, last_step) ON user_mfa TO fyp_app")

    op.create_table(
        "mfa_recovery_codes",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("user_id", sa.String(36), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("code_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("used_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_mfa_recovery_codes_user_id", "mfa_recovery_codes", ["user_id"])
    op.execute("REVOKE ALL ON mfa_recovery_codes FROM fyp_app")
    op.execute("GRANT SELECT, INSERT ON mfa_recovery_codes TO fyp_app")
    op.execute("GRANT UPDATE (used_at) ON mfa_recovery_codes TO fyp_app")

    op.add_column("support_grants", sa.Column("expiry_notice_sent_at", sa.DateTime(timezone=True)))
    op.execute("GRANT UPDATE (expiry_notice_sent_at) ON support_grants TO fyp_app")

    op.execute("""
        CREATE FUNCTION purge_invitations(keep_days integer) RETURNS integer
        LANGUAGE plpgsql SECURITY DEFINER SET search_path = public AS
        $$
        DECLARE
            county record;
            n integer;
            total integer := 0;
            previous text := current_setting('app.jurisdiction', true);
        BEGIN
            IF keep_days IS NULL OR keep_days < 7 THEN
                RAISE EXCEPTION 'purge_invitations: keep at least 7 days';
            END IF;
            FOR county IN SELECT id FROM jurisdictions LOOP
                PERFORM set_config('app.jurisdiction', county.id, true);
                DELETE FROM invitations
                 WHERE accepted_at < now() - make_interval(days => keep_days)
                    OR revoked_at < now() - make_interval(days => keep_days)
                    OR (accepted_at IS NULL AND revoked_at IS NULL AND valid_until < now() - make_interval(days => keep_days));
                GET DIAGNOSTICS n = ROW_COUNT;
                total := total + n;
            END LOOP;
            PERFORM set_config('app.jurisdiction', coalesce(previous, ''), true);
            RETURN total;
        END $$""")
    op.execute("REVOKE ALL ON FUNCTION purge_invitations(integer) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION purge_invitations(integer) TO fyp_app")


def downgrade():
    op.execute("DROP FUNCTION IF EXISTS purge_invitations(integer)")
    op.drop_column("support_grants", "expiry_notice_sent_at")
    op.drop_table("mfa_recovery_codes")
    op.drop_table("user_mfa")
    op.drop_column("sessions", "mfa_at")
