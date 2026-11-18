"""Carry-over of comments to the next round (T7.4, P4)

- `comments.carried_from`: the comment of the previous round this one was copied from when the next round opened.
- `comments.may_be_resolved`: set on a carried comment whose finding the checks no longer produce in the new version: the reviewer is asked to look and close it.
- `comments.resolved_at`, `resolved_by`: a reviewer closed it (the issue is fixed). A resolved comment is not sent.

Revision ID: a1c3e5f79b2d
Revises: f9b1d3e57a2c
"""
import sqlalchemy as sa
from alembic import op

revision = "a1c3e5f79b2d"
down_revision = "f9b1d3e57a2c"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("comments", sa.Column("carried_from", sa.String(36), nullable=True))
    op.add_column("comments", sa.Column("may_be_resolved", sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column("comments", sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("comments", sa.Column("resolved_by", sa.String(36), nullable=True))
    op.create_index("uq_comments_carried_from", "comments", ["carried_from"], unique=True, postgresql_where=sa.text("carried_from IS NOT NULL AND deleted_at IS NULL"))


def downgrade():
    op.drop_index("uq_comments_carried_from", "comments")
    op.drop_column("comments", "resolved_by")
    op.drop_column("comments", "resolved_at")
    op.drop_column("comments", "may_be_resolved")
    op.drop_column("comments", "carried_from")
