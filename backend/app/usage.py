"""AI usage for a county (T10.1, G3): how many model calls, how many tokens, how much came from the cache.

    GET /usage?days=30       (action `usage.read`: county admin)

Counts the county's own `llm_calls` rows (row-level security): calls and tokens by day, by step (the extraction step or the agent that asked), by model; the share answered from the cache
(a cache hit costs nothing); failed calls. Money is not stored (prices change): `config/model_prices.yaml` may give a price per million tokens for a model
(`{model: {in: 0.0, out: 0.0}}`, in US dollars); a model without one shows tokens only, and `cost_usd` is null, so we never show an invented number. The platform's all-counties totals are
`GET /platform/counties` (calls and tokens per county). The monthly budget (G3) is `app/budget.py` and `config/budgets.yaml`; `budget` in the answer is its status.
"""
from datetime import timedelta

import yaml
from sqlalchemy import text

from . import budget, config
from .models import now


def prices():
    path = config.CONFIG_DIR / "model_prices.yaml"
    try:
        return (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("models", {}) if path.exists() else {}
    except Exception:
        return {}


def cost(model, tokens_in, tokens_out, table):
    p = table.get(model)
    if not p or p.get("in") is None or p.get("out") is None:
        return None
    return round((tokens_in * p["in"] + tokens_out * p["out"]) / 1_000_000, 4)


def summary(session, days=30):
    since = now() - timedelta(days=days)
    table = prices()
    rows = session.execute(text(
        "select to_char(date_trunc('day', created_at), 'YYYY-MM-DD') d, step, model, cache_hit, (error is not null) failed, count(*) n, sum(tokens_in) ti, sum(tokens_out) tout, sum(seconds) s "
        "from llm_calls where created_at >= :s group by 1, 2, 3, 4, 5"), {"s": since}).all()
    total = {"calls": 0, "api_calls": 0, "cache_hits": 0, "failed": 0, "tokens_in": 0, "tokens_out": 0, "seconds": 0.0}
    by_day, by_step, by_model = {}, {}, {}
    priced = unpriced = 0
    money = 0.0
    for d, step, model, hit, failed, n, ti, tout, secs in rows:
        ti, tout, secs = int(ti or 0), int(tout or 0), float(secs or 0)
        total["calls"] += n
        if hit:
            total["cache_hits"] += n
        else:
            total["api_calls"] += n
            total["tokens_in"] += ti
            total["tokens_out"] += tout
            total["seconds"] += secs
            c = cost(model, ti, tout, table)
            if c is None:
                unpriced += n
            else:
                priced += n
                money += c
        if failed:
            total["failed"] += n
        for bucket, key in ((by_day, d), (by_step, step), (by_model, model)):
            b = bucket.setdefault(key, {"calls": 0, "api_calls": 0, "tokens_in": 0, "tokens_out": 0})
            b["calls"] += n
            if not hit:
                b["api_calls"] += n
                b["tokens_in"] += ti
                b["tokens_out"] += tout
    total["seconds"] = round(total["seconds"], 1)
    total["cache_share"] = round(total["cache_hits"] / total["calls"], 3) if total["calls"] else None
    total["cost_usd"] = round(money, 4) if priced and not unpriced else None       # a total only when every call's model has a price
    total["cost_known_for"] = {"priced_calls": priced, "unpriced_calls": unpriced}
    listed = lambda d, key: [{key: k, **v} for k, v in sorted(d.items())]
    return {"days": days, "since": since, "budget": budget.status(session), "total": total, "by_day": listed(by_day, "day"), "by_step": sorted(listed(by_step, "step"), key=lambda r: -r["api_calls"]),
            "by_model": listed(by_model, "model")}


def register(app, need, get_session):
    from fastapi import Depends, HTTPException, Query

    @app.get("/usage")
    def county_usage(days: int = Query(30, ge=1, le=365), who=Depends(need("usage.read")), session=Depends(get_session)):
        """This county's AI usage: calls, tokens, cache share, failures, by day, step and model."""
        return summary(session, days)

    @app.get("/projects/{project_id}/budget")
    def project_budget(project_id: str, who=Depends(need("extract.run")), session=Depends(get_session)):
        """The county's AI budget for the month and a rough estimate of the model calls a full run of this application's newest version would send (G3)."""
        from .models import Project, Version
        if session.get(Project, project_id) is None:
            raise HTTPException(404, "Project not found")
        version = session.query(Version).filter_by(project_id=project_id).order_by(Version.number.desc()).first()
        est = budget.estimate(session, version.id) if version else {"pages": 0, "calls": 0}
        st = budget.status(session)
        return {**est, "budget": st, "would_exceed": st["reached"] or (bool(st["limit"]) and st["used"] + est["calls"] > st["limit"])}
