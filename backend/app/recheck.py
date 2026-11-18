"""Re-running the checks after a reviewer corrects a misread value (T6.6, E6).

A correction never changes an extraction row; agents see it through the context (T0.11). So after a correction (or its withdrawal) the agents that read that kind of value are run again on
the same version, and their findings are replaced (a person's decision on a finding is kept, T6.2). Which agents: those that read the corrected table (`AFFECTED`); a seal correction also
reaches the completeness check. The checks are rule code (no Gemini). Only the version under review is re-checked (an older version is history). The correction is saved first and stays even if
a re-check fails; the failure is logged and named in the answer. Logged as `correction.rechecked` with how many findings each agent now has.
"""
import logging
import traceback

from pipeline import agents

from . import activity, jobs, states
from .models import Project, Version
from sqlalchemy import select

log = logging.getLogger("recheck")

AFFECTED = {
    "sheets": ["references", "seals", "sheet_index", "completeness"],
    "facts": ["drawings_vs_reports", "report_citations"],
}


def agents_for(target, field):
    ids = list(AFFECTED.get(target, []))
    if field.startswith("seals.") and "seals" not in ids:
        ids.append("seals")
    return [a for a in ids if a in agents.REGISTRY]


def run(session, who, project_id, version_id, target, field):
    """Re-run the agents a correction of `target.field` can change, on `version_id`. Returns {agent: findings or an error sentence}. Commits per agent."""
    project = session.get(Project, project_id)
    newest = session.scalars(select(Version).where(Version.project_id == project_id).order_by(Version.number.desc())).first()
    if states.locked(project) or newest is None or newest.id != version_id:
        return {}
    out = {}
    for agent_id in agents_for(target, field):
        try:
            out[agent_id] = jobs.run_agent(session, project_id, version_id, agent_id)["findings"]
        except Exception as error:
            session.rollback()
            log.exception("re-check by %s after a correction failed", agent_id)
            out[agent_id] = "".join(traceback.format_exception_only(error)).strip()[:200]
    if out:
        activity.record(session, who, "correction.rechecked", project_id=project_id, version_id=version_id, target=("version", version_id),
                        payload={"agents": {a: v for a, v in out.items()}, "table": target, "field": field})
        session.commit()
    return out
