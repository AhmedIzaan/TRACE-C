"""Reports for a county's supervisors (T10.2, J5): is review getting faster, and are the checks any good? Counts only, never per person (what one reviewer does is sensitive).

    GET /reports/summary?days=90         (action `report.read`: county admin and review lead)

- **Backlog**: applications by state now (closed ones apart), tasks waiting, tasks overdue.
- **Days per round**: for each round released in the window, days from when staff accepted that version into review to when the round was sent (from the activity log), with the average
  and the median; also the days from submission to the county's first decision at intake.
- **Rounds per application**: of the applications approved in the window, how many took one round, two, three or more.
- **Findings**: what reviewers did with what the checks found, per check: confirmed, edited, dismissed (a finding nobody decided is not counted). Dismissed over decided is the false-alarm rate.

Everything is the county's own (row-level security) and computed from the activity log, rounds and decisions: no extra bookkeeping.
"""
from datetime import timedelta
from statistics import median

from sqlalchemy import text

from .models import now

OPEN = ("submitted", "processing", "intake", "in_review", "corrections_sent", "resubmitted", "returned")


def _days(a, b):
    return round((b - a).total_seconds() / 86400, 2)


def summary(session, days=90):
    since = now() - timedelta(days=days)
    state = dict(session.execute(text("select state, count(*) from projects where state <> 'draft' group by state")).all())
    backlog = {"by_state": {s: state.get(s, 0) for s in OPEN}, "closed": {s: state.get(s, 0) for s in ("approved", "withdrawn", "expired")},
               "open_total": sum(state.get(s, 0) for s in OPEN)}
    backlog["tasks_waiting"] = session.execute(text("select count(*) from step_runs s join workflow_runs r on r.id = s.run_id where s.kind = 'human' and s.status = 'waiting' and r.status = 'running'")).scalar()
    backlog["tasks_overdue"] = session.execute(text("select count(*) from step_runs s join workflow_runs r on r.id = s.run_id where s.kind = 'human' and s.status = 'waiting' and r.status = 'running' and s.due_on < current_date")).scalar()

    # a round's days: accepted into review (the nth move to in_review) to released (rounds.released_at, the same n)
    opened = {}
    for pid, at in session.execute(text("select project_id, created_at from activity where event = 'application.state_changed' and payload->>'to' = 'in_review' order by created_at")):
        opened.setdefault(pid, []).append(at)
    per_round = []
    for pid, number, released in session.execute(text("select project_id, number, released_at from rounds where released_at >= :s order by released_at"), {"s": since}):
        starts = opened.get(pid, [])
        # rounds are numbered by version; the nth acceptance opened the nth round that was ever released or the version's own number
        start = starts[number - 1] if len(starts) >= number else (starts[-1] if starts else None)
        if start is not None and start <= released:
            per_round.append(_days(start, released))
    intake = []
    for submitted, decided in session.execute(text(
            "select s.created_at, d.created_at from activity s join lateral (select created_at from activity where project_id = s.project_id and event = 'application.state_changed' "
            "and payload->>'to' in ('in_review', 'returned') and created_at > s.created_at order by created_at limit 1) d on true "
            "where s.event = 'application.submitted' and s.created_at >= :s"), {"s": since}):
        intake.append(_days(submitted, decided))
    rounds = {"released": len(per_round), "average_days": round(sum(per_round) / len(per_round), 1) if per_round else None, "median_days": round(median(per_round), 1) if per_round else None,
              "submission_to_intake_decision_days": {"count": len(intake), "average": round(sum(intake) / len(intake), 1) if intake else None, "median": round(median(intake), 1) if intake else None}}

    counts = [r[0] for r in session.execute(text(
        "select (select count(*) from rounds r where r.project_id = p.id) from projects p join activity a on a.project_id = p.id and a.event = 'application.approved' where a.created_at >= :s"), {"s": since})]
    per_app = {"approved": len(counts), "average_rounds": round(sum(counts) / len(counts), 2) if counts else None,
               "distribution": {"1": sum(1 for c in counts if c <= 1), "2": sum(1 for c in counts if c == 2), "3+": sum(1 for c in counts if c >= 3)}}

    latest = session.execute(text(
        "select agent, decision, count(*) from (select distinct on (project_id, agent, fingerprint) agent, decision from finding_decisions where created_at >= :s "
        "order by project_id, agent, fingerprint, created_at desc) d where decision <> 'reopened' group by agent, decision"), {"s": since}).all()
    by_agent = {}
    for agent, decision, n in latest:
        by_agent.setdefault(agent, {"confirmed": 0, "edited": 0, "dismissed": 0})[decision] += n
    for v in by_agent.values():
        total = sum(v.values())
        v["decided"], v["dismissed_share"] = total, round(v["dismissed"] / total, 3) if total else None
    custom_agents = [a for a in by_agent if a.startswith("custom_")]
    agent_labels = dict(session.execute(text(
        "select distinct on (agent) agent, title from step_runs where agent = any(:agents) and title is not null "
        "order by agent, created_at desc"), {"agents": custom_agents}).all()) if custom_agents else {}
    findings = {"by_agent": dict(sorted(by_agent.items())), "decided": sum(v["decided"] for v in by_agent.values()),
                "dismissed": sum(v["dismissed"] for v in by_agent.values()), "agent_labels": agent_labels}
    return {"days": days, "since": since, "backlog": backlog, "rounds": rounds, "rounds_per_application": per_app, "findings": findings}


def register(app, need, get_session):
    from fastapi import Depends, Query

    @app.get("/reports/summary")
    def reports_summary(days: int = Query(90, ge=1, le=730), who=Depends(need("report.read")), session=Depends(get_session)):
        """The county's numbers for the last `days` days (backlog, days per round, rounds per application, findings confirmed vs dismissed). No per-person numbers."""
        return summary(session, days)
