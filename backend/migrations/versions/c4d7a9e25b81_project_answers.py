"""projects.answers (T2.3)

`projects.answers`: the application's answers to the form of the config version it pins (`config_versions.content.form`), as one JSON
object. Null for applications made before configuration existed, and for ones made without answers: they keep their form columns
(`new_foundations`, `structural_work`, ...), and the slot conditions read those (`app/slots.py`). Runs as the owner; no policy change
(`projects` already has row-level security).

Revision ID: c4d7a9e25b81
Revises: b2e8f4a61d75
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c4d7a9e25b81"
down_revision = "b2e8f4a61d75"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("answers", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_column("projects", "answers")
