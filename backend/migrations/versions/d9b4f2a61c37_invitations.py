"""invitations, and memberships.expires_at (T1.6)

`invitations` is a county table (`jurisdiction_id`, row-level security like the others): a pending, single-use, emailed
invitation to a role. Its token is only a hash. Accepting happens before the person has a county context, so the function
`invitation_jurisdiction(hash)` (SECURITY DEFINER, like `file_hash_in_use`) answers one thing: the county of a pending,
unexpired token, or null. `memberships.expires_at` is the optional end date of an outside reviewer's access (A11).
Runs as the table owner.

Revision ID: d9b4f2a61c37
Revises: c3e7a9b15d28
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d9b4f2a61c37"
down_revision = "c3e7a9b15d28"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"
ROLES = "role in ('county_admin', 'review_lead', 'reviewer', 'outside_reviewer')"


def upgrade():
    op.add_column("memberships", sa.Column("expires_at", sa.DateTime(timezone=True)))
    op.create_check_constraint("ck_memberships_expires", "memberships", "role = 'outside_reviewer' OR expires_at IS NULL")

    op.create_table(
        "invitations",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("email", sa.String(254), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("limits", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("expires_at", sa.DateTime(timezone=True)),
        sa.Column("token_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("invited_by", sa.String(36), sa.ForeignKey("users.id", ondelete="SET NULL")),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("valid_until", sa.DateTime(timezone=True), nullable=False),
        sa.Column("accepted_at", sa.DateTime(timezone=True)),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("email = lower(email)", name="ck_invitations_email_lower"),
        sa.CheckConstraint(ROLES, name="ck_invitations_role"),
        sa.CheckConstraint("role = 'outside_reviewer' OR limits = '{}'::jsonb", name="ck_invitations_limits"),
        sa.CheckConstraint("role = 'outside_reviewer' OR expires_at IS NULL", name="ck_invitations_expires"),
    )
    op.create_index("ix_invitations_jurisdiction_id", "invitations", ["jurisdiction_id"])
    op.create_index("ix_invitations_pending", "invitations", ["jurisdiction_id", "email"], unique=True,
                    postgresql_where=sa.text("accepted_at IS NULL AND revoked_at IS NULL"))
    op.execute("REVOKE ALL ON invitations FROM fyp_app")       # default privileges would add DELETE; invitations are revoked or accepted, never deleted by the app
    op.execute("GRANT SELECT, INSERT, UPDATE ON invitations TO fyp_app")
    op.execute("ALTER TABLE invitations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE invitations FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON invitations USING ({SAME}) WITH CHECK ({SAME})")

    op.execute("""
        CREATE FUNCTION invitation_jurisdiction(hash text) RETURNS text
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
        $$ SELECT jurisdiction_id FROM invitations
           WHERE token_hash = hash AND accepted_at IS NULL AND revoked_at IS NULL AND valid_until > now() $$""")
    op.execute("REVOKE ALL ON FUNCTION invitation_jurisdiction(text) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION invitation_jurisdiction(text) TO fyp_app")


def downgrade():
    op.execute("DROP FUNCTION IF EXISTS invitation_jurisdiction(text)")
    op.drop_table("invitations")
    op.drop_constraint("ck_memberships_expires", "memberships")
    op.drop_column("memberships", "expires_at")
