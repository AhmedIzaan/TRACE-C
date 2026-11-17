"""Comments and internal notes (T6.3, I1, I11, I13)

- `comments`: what a reviewer writes about an application. `kind` is `comment` (goes to the applicant when the round is released, T6.5) or `note` (staff only,
  never sent). A comment made from a finding carries the finding's agent and fingerprint, its code reference and its evidence (the boxes), so the applicant's
  letter can show where. `round` is the review round it belongs to (the version number until T6.5 adds rounds); `released_at` is null until the lead releases the round.
  `row_version` is the version check of I13: a save must name the version it read, so nobody silently overwrites another person's edit. `deleted_at`: withdrawn
  (only before release).
- `comment_revisions`: every wording a comment has had, with who and when (the first is the creation). Append-only like the activity log: the app role has INSERT
  and SELECT and a trigger refuses the rest (the owner may DELETE inside a transaction that sets `app.purge_decisions = 'on'`: test clean-up).
Both are county tables with row-level security enabled and forced. The comment ids in revisions have no foreign key, so history outlives a comment row.

Revision ID: d6f8b0c24e57
Revises: c5e7a9b13d46
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d6f8b0c24e57"
down_revision = "c5e7a9b13d46"
branch_labels = None
depends_on = None

SAME = "jurisdiction_id = current_setting('app.jurisdiction', true)"


def rls(table):
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(f"CREATE POLICY jurisdiction_isolation ON {table} USING ({SAME}) WITH CHECK ({SAME})")


def upgrade():
    op.create_table(
        "comments",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("version_id", sa.String(36), sa.ForeignKey("versions.id", ondelete="CASCADE"), nullable=False),
        sa.Column("round", sa.Integer(), nullable=False),
        sa.Column("kind", sa.String(10), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("finding_agent", sa.String(60)),
        sa.Column("finding_fingerprint", sa.String(40)),
        sa.Column("code_ref", postgresql.JSONB()),
        sa.Column("evidence", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("author_id", sa.String(36), nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("released_at", sa.DateTime(timezone=True)),
        sa.Column("deleted_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("kind in ('comment', 'note')", name="ck_comments_kind"),
        sa.CheckConstraint("kind = 'comment' OR (finding_agent IS NULL AND released_at IS NULL)", name="ck_comments_note_stays_internal"),
    )
    op.create_index("ix_comments_jurisdiction_id", "comments", ["jurisdiction_id"])
    op.create_index("ix_comments_project", "comments", ["project_id", "round", "created_at"])
    op.create_index("uq_comments_finding_round", "comments", ["project_id", "round", "finding_agent", "finding_fingerprint"], unique=True,
                    postgresql_where=sa.text("finding_agent IS NOT NULL AND deleted_at IS NULL"))
    rls("comments")
    op.create_table(
        "comment_revisions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id"), nullable=False),
        sa.Column("comment_id", sa.String(36), nullable=False),
        sa.Column("row_version", sa.Integer(), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("edited_by", sa.String(36), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_comment_revisions_jurisdiction_id", "comment_revisions", ["jurisdiction_id"])
    op.create_index("ix_comment_revisions_comment", "comment_revisions", ["jurisdiction_id", "comment_id", "row_version"])
    op.execute("REVOKE ALL ON comment_revisions FROM fyp_app")
    op.execute("GRANT SELECT, INSERT ON comment_revisions TO fyp_app")
    rls("comment_revisions")
    op.execute("""
        CREATE FUNCTION comment_revisions_append_only() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            IF TG_OP = 'DELETE' AND current_setting('app.purge_decisions', true) = 'on' THEN
                RETURN OLD;
            END IF;
            RAISE EXCEPTION 'comment_revisions is append-only: % refused', TG_OP USING ERRCODE = 'insufficient_privilege';
        END $$""")
    op.execute("CREATE TRIGGER comment_revisions_no_change BEFORE UPDATE OR DELETE ON comment_revisions FOR EACH ROW EXECUTE FUNCTION comment_revisions_append_only()")
    op.execute("CREATE TRIGGER comment_revisions_no_truncate BEFORE TRUNCATE ON comment_revisions FOR EACH STATEMENT EXECUTE FUNCTION comment_revisions_append_only()")


def downgrade():
    op.execute("DROP TABLE comment_revisions")
    op.execute("DROP FUNCTION comment_revisions_append_only()")
    op.execute("DROP TABLE comments")
