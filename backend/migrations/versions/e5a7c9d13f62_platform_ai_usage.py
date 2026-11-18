"""Platform-wide AI usage (T10.1)

`platform_ai_usage(since)`: SECURITY DEFINER (the platform root reads across counties, which the app role cannot), one row per county, day and step with the counts of model calls,
calls answered from the cache, failed calls and tokens. Counts only: no project, file or content. The API calls it only for a platform root (`GET /platform/usage`).
Runs as the table owner.

Revision ID: e5a7c9d13f62
Revises: d4f6b8c03e59
"""
from alembic import op

revision = "e5a7c9d13f62"
down_revision = "d4f6b8c03e59"
branch_labels = None
depends_on = None


def upgrade():
    op.execute("""
        CREATE FUNCTION platform_ai_usage(since timestamptz) RETURNS TABLE (
            county_id text, slug text, day date, step text,
            api_calls bigint, cache_hits bigint, failed bigint, tokens_in bigint, tokens_out bigint)
        LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public AS
        $$ SELECT c.jurisdiction_id, j.slug, (c.created_at AT TIME ZONE 'UTC')::date, c.step,
              count(*) FILTER (WHERE NOT c.cache_hit AND c.error IS NULL),
              count(*) FILTER (WHERE c.cache_hit),
              count(*) FILTER (WHERE c.error IS NOT NULL),
              coalesce(sum(c.tokens_in) FILTER (WHERE NOT c.cache_hit), 0),
              coalesce(sum(c.tokens_out) FILTER (WHERE NOT c.cache_hit), 0)
           FROM llm_calls c JOIN jurisdictions j ON j.id = c.jurisdiction_id
           WHERE c.created_at >= since
           GROUP BY 1, 2, 3, 4 $$""")
    op.execute("REVOKE ALL ON FUNCTION platform_ai_usage(timestamptz) FROM PUBLIC")
    op.execute("GRANT EXECUTE ON FUNCTION platform_ai_usage(timestamptz) TO fyp_app")


def downgrade():
    op.execute("DROP FUNCTION IF EXISTS platform_ai_usage(timestamptz)")
