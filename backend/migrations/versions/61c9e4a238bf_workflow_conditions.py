"""Allow recorded condition steps in workflow runs.

Revision ID: 61c9e4a238bf
Revises: f6c8e0a24b95
"""
from alembic import op


revision = "61c9e4a238bf"
down_revision = "f6c8e0a24b95"
branch_labels = None
depends_on = None


def upgrade():
    op.drop_constraint("ck_step_runs_kind", "step_runs", type_="check")
    op.create_check_constraint("ck_step_runs_kind", "step_runs", "kind in ('agent', 'human', 'condition')")


def downgrade():
    op.drop_constraint("ck_step_runs_kind", "step_runs", type_="check")
    op.create_check_constraint("ck_step_runs_kind", "step_runs", "kind in ('agent', 'human')")
