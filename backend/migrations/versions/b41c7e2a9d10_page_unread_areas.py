"""page unread areas

Revision ID: b41c7e2a9d10
Revises: 8899df230ffc
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = 'b41c7e2a9d10'
down_revision = '8899df230ffc'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column('pages', sa.Column('unread', postgresql.JSONB(astext_type=sa.Text()), nullable=False,
                                     server_default=sa.text("'[]'::jsonb")))


def downgrade() -> None:
    op.drop_column('pages', 'unread')
