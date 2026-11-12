"""versions: every file, job and extraction row belongs to a version

One version (v1) per project. It is `frozen` when the project has an extraction job, else `open`.
All existing rows are set to it; then version_id is made NOT NULL.

Revision ID: f1c92a7b3d54
Revises: e8b3f1a4c6d2
"""
import sqlalchemy as sa
from alembic import op

revision = "f1c92a7b3d54"
down_revision = "e8b3f1a4c6d2"
branch_labels = None
depends_on = None

TABLES = ["files", "jobs", "pages", "blocks", "documents", "sheets", "regions", "sections", "tables", "statements",
          "links", "facts"]


def upgrade():
    op.create_table(
        "versions",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("project_id", sa.String(36), sa.ForeignKey("projects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("number", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("frozen_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_versions_project_id", "versions", ["project_id"])
    op.create_index("ix_versions_project_number", "versions", ["project_id", "number"], unique=True)
    op.execute("""
        INSERT INTO versions (id, project_id, number, status, created_at, frozen_at)
        SELECT gen_random_uuid()::text, p.id, 1,
               CASE WHEN e.first IS NULL THEN 'open' ELSE 'frozen' END, p.created_at, e.first
        FROM projects p
        LEFT JOIN (SELECT project_id, min(created_at) AS first FROM jobs WHERE kind = 'extraction' GROUP BY project_id) e
          ON e.project_id = p.id""")
    for table in TABLES:
        op.add_column(table, sa.Column("version_id", sa.String(36)))
        op.execute(f"UPDATE {table} t SET version_id = v.id FROM versions v WHERE v.project_id = t.project_id")
        op.alter_column(table, "version_id", nullable=False)
        op.create_foreign_key(f"fk_{table}_version_id", table, "versions", ["version_id"], ["id"], ondelete="CASCADE")
        op.create_index(f"ix_{table}_version_id", table, ["version_id"])


def downgrade():
    for table in TABLES:
        op.drop_index(f"ix_{table}_version_id", table_name=table)
        op.drop_constraint(f"fk_{table}_version_id", table, type_="foreignkey")
        op.drop_column(table, "version_id")
    op.drop_table("versions")
