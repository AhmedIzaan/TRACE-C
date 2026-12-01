"""Allow notify steps in workflow runs (T11.4).

Revision ID: a4d2f7c81e36
Revises: 61c9e4a238bf
"""
from alembic import op


revision = "a4d2f7c81e36"
down_revision = "61c9e4a238bf"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("ck_step_runs_kind", "step_runs", type_="check")
    op.create_check_constraint("ck_step_runs_kind", "step_runs", "kind in ('agent', 'human', 'condition', 'notify')")


def downgrade():
    op.drop_constraint("ck_step_runs_kind", "step_runs", type_="check")
    op.create_check_constraint("ck_step_runs_kind", "step_runs", "kind in ('agent', 'human', 'condition')")
