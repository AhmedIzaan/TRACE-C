"""code library: code_sections (T2.6)

`code_sections`: section number, title, our own summary and key values of building-code sections (IBC, CBC, ASCE 7, IRC), no code text
(decision P11). A global reference table: no jurisdiction_id and no row-level security. The app role can only SELECT it; the loader
(`scripts/load_code_library.py`, run as the owner) writes it. Runs as the owner.

Revision ID: d6f2a8c41b95
Revises: c4d7a9e25b81
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "d6f2a8c41b95"
down_revision = "c4d7a9e25b81"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "code_sections",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("code", sa.String(10), nullable=False),
        sa.Column("edition", sa.String(10), nullable=False),
        sa.Column("section", sa.String(40), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("summary", sa.String(400), nullable=False),
        sa.Column("key_values", postgresql.JSONB(), nullable=False, server_default="{}"),
        sa.Column("related", postgresql.JSONB(), nullable=False, server_default="[]"),
        sa.Column("source_note", sa.String(400), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("code in ('IBC', 'CBC', 'ASCE7', 'IRC')", name="ck_code_sections_code"),
    )
    op.create_index("ux_code_sections_ref", "code_sections", ["code", "edition", "section"], unique=True)
    op.execute("REVOKE ALL ON code_sections FROM fyp_app")
    op.execute("GRANT SELECT ON code_sections TO fyp_app")


def downgrade():
    op.drop_table("code_sections")
