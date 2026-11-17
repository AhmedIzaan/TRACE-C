"""Decisions on findings (T6.2, F2, I10): a person confirms, edits or dismisses what an agent found. Agents suggest; people decide, and only people change a finding's status.

Every decision is a new row in `finding_decisions` (append-only: who, when, the reason, the edited sentence). The newest row for a finding (named by agent and
fingerprint, which stay the same when an agent runs again or a new version comes in) is its current decision. `findings.status` follows it (suggested, confirmed, edited,
dismissed) and is put back after an agent replaces its findings (`status_for`), so a rerun never loses a decision. Dismissing needs a reason; editing needs the new sentence;
reopening puts a decided finding back to suggested.

Routes (`register`): POST /findings/{id}/decision, GET /findings/{id}/decisions. Action: `finding.decide` (county staff who review).
"""
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from . import activity, authz, states
from .models import Finding, FindingDecision, Project, User

STATUS = {"confirmed": "confirmed", "edited": "edited", "dismissed": "dismissed", "reopened": "suggested"}


class DecisionIn(BaseModel):
    decision: Literal["confirmed", "edited", "dismissed", "reopened"]
    reason: str | None = Field(default=None, max_length=1000)
    edited_sentence: str | None = Field(default=None, max_length=500)


def latest(session, project_id):
    """{(agent, fingerprint): the newest decision row} for an application."""
    newest = (select(func.max(FindingDecision.created_at), FindingDecision.agent, FindingDecision.fingerprint)
              .where(FindingDecision.project_id == project_id).group_by(FindingDecision.agent, FindingDecision.fingerprint).subquery())
    rows = session.scalars(select(FindingDecision).join(newest, (FindingDecision.agent == newest.c.agent) & (FindingDecision.fingerprint == newest.c.fingerprint)
                                                        & (FindingDecision.created_at == newest.c.max)).where(FindingDecision.project_id == project_id)).all()
    return {(r.agent, r.fingerprint): r for r in rows}


def status_for(decisions, agent, fingerprint):
    """The finding's status after its newest decision (`suggested` when nobody decided)."""
    row = decisions.get((agent, fingerprint))
    return STATUS[row.decision] if row else "suggested"


def shown(row, names):
    """A decision row as the API shows it."""
    return {"id": row.id, "decision": row.decision, "reason": row.reason, "edited_sentence": row.edited_sentence, "sentence": row.sentence,
            "by": row.decided_by, "by_name": names.get(row.decided_by), "at": row.created_at}


def names_of(session, rows):
    ids = {r.decided_by for r in rows}
    return dict(session.execute(select(User.id, User.name).where(User.id.in_(ids))).all()) if ids else {}


def decide(session, who, finding, body):
    """Record a person's decision on a finding. Returns the new row. Does not commit."""
    states.need_open(session.get(Project, finding.project_id))
    decision, reason, edited = body.decision, (body.reason or "").strip() or None, (body.edited_sentence or "").strip() or None
    current = latest(session, finding.project_id).get((finding.agent, finding.fingerprint))
    was = STATUS[current.decision] if current else "suggested"
    if decision == "dismissed" and (not reason or len(reason) < 3):
        raise HTTPException(422, "Say why you are dismissing it (a few words).")
    if decision == "edited" and (not edited or len(edited) < 3):
        raise HTTPException(422, "Write the sentence the applicant should read instead.")
    if decision != "edited":
        edited = None
    if decision == "reopened" and was == "suggested":
        raise HTTPException(409, "Nobody has decided this finding yet.")
    if decision == STATUS_INV.get(was) and decision != "edited" and (current.reason or None) == reason:
        raise HTTPException(409, "That is already the decision.")
    row = FindingDecision(project_id=finding.project_id, version_id=finding.version_id, agent=finding.agent, fingerprint=finding.fingerprint, decision=decision,
                          reason=reason, edited_sentence=edited, sentence=finding.sentence, decided_by=who.user.id)
    session.add(row)
    for f in session.scalars(select(Finding).where(Finding.project_id == finding.project_id, Finding.agent == finding.agent, Finding.fingerprint == finding.fingerprint)):
        f.status = STATUS[decision]
    activity.record(session, who, "finding.decided", project_id=finding.project_id, version_id=finding.version_id, target=("finding", finding.id),
                    payload={"agent": finding.agent, "kind": finding.kind, "decision": decision, "from": was})
    session.flush()
    return row


STATUS_INV = {"confirmed": "confirmed", "edited": "edited", "dismissed": "dismissed", "suggested": "reopened"}


def register(app, need, get_session):
    from fastapi import Depends

    @app.post("/findings/{finding_id}/decision")
    def decide_finding(finding_id: str, body: DecisionIn, who=Depends(need("finding.decide")), session=Depends(get_session)):
        finding = session.get(Finding, finding_id)
        row = decide(session, who, finding, body)
        session.commit()
        return shown(row, {who.user.id: who.user.name})

    @app.get("/findings/{finding_id}/decisions")
    def finding_history(finding_id: str, who=Depends(need("finding.read")), session=Depends(get_session)):
        """Every decision on this finding (agent and fingerprint), oldest first."""
        finding = session.get(Finding, finding_id)
        disciplines = authz.finding_disciplines(who)         # an outside reviewer sees only the disciplines it was given
        if disciplines is not None and finding.discipline not in disciplines:
            raise HTTPException(404, "Not found")
        rows = session.scalars(select(FindingDecision).where(FindingDecision.project_id == finding.project_id, FindingDecision.agent == finding.agent,
                                                             FindingDecision.fingerprint == finding.fingerprint).order_by(FindingDecision.created_at)).all()
        names = names_of(session, rows)
        return [shown(r, names) for r in rows]
