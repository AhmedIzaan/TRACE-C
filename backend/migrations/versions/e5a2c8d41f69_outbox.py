"""outbox: side effects written in the caller's transaction and sent by the worker (T1.5)

A platform table: no row-level security, so no jurisdiction_id policy (the column is nullable, for reporting). The app
role gets table privileges through the default privileges of T1.1; granted explicitly here as well.

Revision ID: e5a2c8d41f69
Revises: d4e1a7c93b58
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "e5a2c8d41f69"
down_revision = "d4e1a7c93b58"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "outbox",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("jurisdiction_id", sa.String(36), sa.ForeignKey("jurisdictions.id")),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("payload", postgresql.JSONB(), nullable=False),
        sa.Column("status", sa.String(10), nullable=False, server_default="pending"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("next_attempt_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("claimed_at", sa.DateTime(timezone=True)),
        sa.Column("last_error", sa.Text()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("sent_at", sa.DateTime(timezone=True)),
    )
    op.create_index("ix_outbox_jurisdiction_id", "outbox", ["jurisdiction_id"])
    op.create_index("ix_outbox_due", "outbox", ["status", "next_attempt_at"])
    op.execute("GRANT SELECT, INSERT, UPDATE, DELETE ON outbox TO fyp_app")


def downgrade():
    op.drop_table("outbox")
