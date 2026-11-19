"""Platform-editable AI budget (T10.1, G3)

`platform_set_budget(county, monthly, daily)`: SECURITY DEFINER, because the app role cannot write `jurisdictions`. It sets `jurisdictions.settings.ai_calls_per_month` and `ai_calls_per_day`
(a number; 0 means no limit; null removes that key, so the file's default applies again; both are always given, the unchanged one as it is). The API calls it only for a platform root (`PUT /platform/counties/{id}/budget`).
Runs as the table owner.

Revision ID: f6c8e0a24b95
Revises: e5a7c9d13f62
"""
from alembic import op

revision = "f6c8e0a24b95"
down_revision = "e5a7c9d13f62"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE FUNCTION platform_set_budget(county text, monthly integer, daily integer) RETURNS boolean
        LANGUAGE sql SECURITY DEFINER SET search_path = public AS
        $$ WITH u AS (
               UPDATE jurisdictions SET settings =
                   (coalesce(settings, '{}'::jsonb) - 'ai_calls_per_month' - 'ai_calls_per_day')
                   || (CASE WHEN monthly IS NULL THEN '{}'::jsonb ELSE jsonb_build_object('ai_calls_per_month', monthly) END)
                   || (CASE WHEN daily IS NULL THEN '{}'::jsonb ELSE jsonb_build_object('ai_calls_per_day', daily) END)
               WHERE id = county RETURNING 1)
           SELECT EXISTS (SELECT 1 FROM u) $$""")
    op.execute("REVOKE ALL ON FUNCTION platform_set_budget(text, integer, integer) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION platform_set_budget(text, integer, integer) TO fyp_app")


def downgrade():
    op.execute("DROP FUNCTION IF EXISTS platform_set_budget(text, integer, integer)")
