"""Code editions on an application (T8.1, H4, H7)

`projects.code_editions`: the code editions this application is reviewed against, fixed when it is submitted (or made by staff): `{code: {edition, source, on, reason?, by?, at?}}`.
`source` is `county` (the edition the county had adopted on the submission date, from its settings) or `override` (a reviewer set another edition, with a reason). Null on older applications:
agents then use the editions in force on the day it was created, as before.

Revision ID: c3e5a7b92d48
Revises: b2d4f6a81c37
"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c3e5a7b92d48"
down_revision = "b2d4f6a81c37"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("projects", sa.Column("code_editions", postgresql.JSONB(), nullable=True))


def downgrade():
    op.drop_column("projects", "code_editions")
