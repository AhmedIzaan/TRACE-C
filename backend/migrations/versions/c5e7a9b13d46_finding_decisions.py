"""Decisions on findings (T6.2, F2, I10)

`finding_decisions`: every decision a person makes on a finding (confirmed, edited, dismissed, reopened), with who, when, the reason and, for an edit, the new
sentence. Append-only like the activity log: the app role has INSERT and SELECT only and a trigger refuses UPDATE, DELETE and TRUNCATE (the owner may DELETE only inside a
transaction that sets `app.purge_decisions = 'on'`: test clean-up). The finding is named by agent and fingerprint (stable across runs and versions), with
no foreign keys, so a decision outlives a finding the agent rewrites. The newest row for a finding is its current decision.
County table: `jurisdiction_id`, row-level security enabled and forced with the standard policy.

Revision ID: c5e7a9b13d46
Revises: b4d6f8a02c35
"""
import sqlalchemy as sa
from alembic import op

revision = "c5e7a9b13d46"
down_revision = "b4d6f8a02c35"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def upgrade():
    op.create_table(
        "finding_decisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("project_id", sa.String(36), nullable=False),
        sa.Column("version_id", sa.String(36), nullable=False),
        sa.Column("agent", sa.String(60), nullable=False),
        sa.Column("fingerprint", sa.String(40), nullable=False),
        sa.Column("decision", sa.String(10), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("edited_sentence", sa.Text()),
        sa.Column("sentence", sa.Text(), nullable=False),
        sa.Column("decided_by", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("decision in ('confirmed', 'edited', 'dismissed', 'reopened')", name="ck_finding_decisions_decision"),
    )
    op.create_index("ix_finding_decisions_jurisdiction_id", "finding_decisions", ["jurisdiction_id"])
    op.create_index("ix_finding_decisions_finding", "finding_decisions", ["jurisdiction_id", "project_id", "agent", "fingerprint", "created_at"])
    op.execute("REVOKE ALL ON finding_decisions FROM fyp_app")
    op.execute("GRANT SELECT, INSERT ON finding_decisions TO fyp_app")
    op.execute("ALTER TABLE finding_decisions ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE finding_decisions FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON finding_decisions USING ({SAME}) WITH CHECK ({SAME})")
    op.execute("""
        CREATE FUNCTION finding_decisions_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND current_setting('app.purge_decisions', true) = 'on' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'finding_decisions is append-only: % refused', TG_OP USING ERRCODE = 'insufficient_privilege';
        END $$""")
    op.execute("CREATE TRIGGER finding_decisions_no_change BEFORE UPDATE OR DELETE ON finding_decisions FOR EACH ROW EXECUTE FUNCTION finding_decisions_append_only()")
    op.execute("CREATE TRIGGER finding_decisions_no_truncate BEFORE TRUNCATE ON finding_decisions FOR EACH STATEMENT EXECUTE FUNCTION finding_decisions_append_only()")


def downgrade():
    op.execute("DROP TABLE finding_decisions")
    op.execute("DROP FUNCTION finding_decisions_append_only()")
