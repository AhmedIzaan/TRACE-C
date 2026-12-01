"""Test runs of a permit type's workflow on an application (T11.5, F12).

A county admin tests the builder's working copy (validated as the editor validates it) on one application in the county that has a
frozen version. The test walks the graph in dependency order with the same code a real run uses, but writes nothing for the
application:
- conditions: `workflow_conditions.outcomes` on the application's own answers; a step behind a condition that does not match is skipped;
- registered checks: the agent runs on the stored data and its findings are kept in the test (`jobs.collect_findings`), never stored;
- custom AI checks: `custom_checks.collect` and `evaluate` with one model request (response cache, `GEMINI_VISION`, county budget),
  logged to `llm_calls` as step `workflow_test`;
- human steps: "would wait" in their queue, then count as passed so the rest of the path shows;
- notify steps: the recipients and the filled subject (`workflow_notify.emails`); nothing is queued.
A failed step keeps its error, the steps after it are `blocked`, other branches go on. Each step's findings are compared with the
application's live findings of the same check by fingerprint (new / gone / same).

Stored in `workflow_tests` (the last `KEEP` per permit type), run as an RQ job on the workflow queue, one running test per permit
type, a test older than `TIMEOUT` counts as failed. County admins only (`config.manage`); one `workflow.tested` activity row per test.
"""
import os
from datetime import timedelta

from fastapi import Depends, HTTPException
from pydantic import BaseModel
from redis import Redis
from rq import Queue
from sqlalchemy import delete, select
from sqlalchemy.exc import IntegrityError

from pipeline import agents

from . import activity, budget, config, custom_checks, jobs, permit_config, workflow, workflow_conditions, workflow_notify
from .context import Context
from .db import Session, use_jurisdiction
from .models import Finding, PermitType, Project, Version, WorkflowTest, now

KEEP = 10
TIMEOUT = timedelta(minutes=15)
MAX_FINDINGS = 50          # per step, in the stored result
MAX_EMAILS = 25            # per notify step, in the stored result


class TestIn(BaseModel):
    workflow: dict
    project_id: str


# ---------- reading ----------

def _graph(ctx, key, choice):
    """The working copy's graph, validated as the editor validates it (422 with the problems)."""
    if "graph" not in (choice or {}):
        raise HTTPException(422, "Open the workflow builder to test a workflow.")
    return permit_config.preview_workflow(ctx, key, permit_config.WorkflowPreviewIn(workflow=choice))["graph"]


def _sample(session, project_id):
    """(project, its newest version) when the application can be tested: in this county, with a frozen (extracted) newest version."""
    project = session.get(Project, project_id)
    version = session.scalar(select(Version).where(Version.project_id == project_id).order_by(Version.number.desc()).limit(1)) if project else None
    if project is None or version is None or version.status != "frozen":
        raise HTTPException(422, "Choose an application whose plans have been read.")
    return project, version


def samples(session):
    """Applications a test can run on: each one's newest version is frozen. Newest first."""
    newest = (select(Version.project_id, Version.id, Version.number, Version.status)
              .distinct(Version.project_id).order_by(Version.project_id, Version.number.desc()).subquery())
    rows = session.execute(select(Project, newest.c.number).join(newest, newest.c.project_id == Project.id)
                           .where(newest.c.status == "frozen").order_by(Project.created_at.desc()).limit(100)).all()
    return [{"id": p.id, "name": p.name, "record_number": p.record_number, "permit_type": p.permit_type, "state": p.state, "version": number}
            for p, number in rows]


def _expire(session, permit_type_id=None):
    """Tests running for longer than TIMEOUT failed (a worker died or the job timed out)."""
    query = select(WorkflowTest).where(WorkflowTest.status == "running", WorkflowTest.created_at < now() - TIMEOUT)
    if permit_type_id:
        query = query.where(WorkflowTest.permit_type_id == permit_type_id)
    for test in session.scalars(query.with_for_update(skip_locked=True)):
        test.status, test.error, test.finished_at = "failed", "The test took longer than 15 minutes and was stopped.", now()


def _shown(test, full=True):
    out = {"id": test.id, "project_id": test.project_id, "version_id": test.version_id, "status": test.status, "error": test.error,
           "created_at": test.created_at, "finished_at": test.finished_at, "graph": test.graph,
           "project_name": (test.result or {}).get("project_name"), "summary": (test.result or {}).get("summary")}
    if full:
        out["steps"] = (test.result or {}).get("steps", [])
    return out


def _custom_steps(session, project, graph):
    """Custom AI checks that would ask the model: not behind a condition that does not match."""
    outcomes = workflow_conditions.outcomes(session, project, graph)
    gates = workflow_conditions.targets(graph)
    return [n for n in graph["nodes"] if n["type"] == "custom"
            and not (n["id"] in gates and outcomes.get(gates[n["id"]], {}).get("outcome") == "not_matched")]


def estimate(ctx, key, body):
    graph = _graph(ctx, key, body.workflow)
    project, _ = _sample(ctx.session, body.project_id)
    custom = _custom_steps(ctx.session, project, graph)
    return {"custom_checks": len(custom), "model_calls_max": len(custom), "budget": budget.status(ctx.session),
            "model_access": os.environ.get("GEMINI_VISION") == "1" or os.environ.get("GEMINI_OFFLINE") == "1"}


# ---------- starting ----------

def start(ctx, key, body):
    session = ctx.session
    permit = permit_config._lock_type(session, key)
    graph = _graph(ctx, key, body.workflow)
    project, version = _sample(session, body.project_id)
    _expire(session, permit.id)
    if session.scalar(select(WorkflowTest.id).where(WorkflowTest.permit_type_id == permit.id, WorkflowTest.status == "running")):
        raise HTTPException(409, "A test of this workflow is already running. Wait for it to finish.")
    test = WorkflowTest(permit_type_id=permit.id, project_id=project.id, version_id=version.id, graph=graph,
                        started_by=ctx.who.user.id, result={"project_name": project.name})
    session.add(test)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "A test of this workflow is already running. Wait for it to finish.")
    activity.record(session, ctx.who, "workflow.tested", target=("permit_type", permit.id),
                    payload={"key": permit.key, "test": test.id, "project": project.id, "steps": len(graph["nodes"])})
    old = session.scalars(select(WorkflowTest.id).where(WorkflowTest.permit_type_id == permit.id, WorkflowTest.status != "running")
                          .order_by(WorkflowTest.created_at.desc()).offset(KEEP - 1)).all()
    if old:
        session.execute(delete(WorkflowTest).where(WorkflowTest.id.in_(old)))
    session.commit()
    dispatch(ctx.who.jurisdiction_id, test.id)
    return _shown(test)


def dispatch(jurisdiction_id, test_id):
    Queue(workflow.QUEUE, connection=Redis.from_url(config.REDIS_URL)).enqueue(
        "app.workflow_test.execute", test_id, jurisdiction_id, job_timeout=int(TIMEOUT.total_seconds()))


# ---------- the worker ----------

def execute(test_id, jurisdiction_id):
    """The RQ job: simulate, then save the outcome. Reads in one session, writes the result in another."""
    with use_jurisdiction(jurisdiction_id):
        with Session() as session:
            test = session.get(WorkflowTest, test_id)
            if test is None or test.status != "running":
                return
            project, graph = session.get(Project, test.project_id), test.graph
            try:
                result, error = simulate(session, project, test.version_id, graph), None
            except Exception as e:          # an unexpected failure ends the test, not the worker
                result, error = None, f"The test stopped: {e}"[:500]
            session.rollback()              # the simulation writes nothing; drop anything a check left in the session
        with Session() as session:
            test = session.get(WorkflowTest, test_id, with_for_update=True)
            if test is None or test.status != "running":
                return
            test.status = "failed" if error else "done"
            test.error, test.finished_at = error, now()
            test.result = {**(test.result or {}), **(result or {})}
            session.commit()


def _finding(f):
    first = (f.evidence or [{}])[0]
    return {"fingerprint": f.fingerprint, "severity": f.severity, "kind": f.kind, "sentence": f.sentence,
            "quote": first.get("quote"), "page_id": first.get("page_id"), "code_ref": f.code_ref}


def _compare(session, version_id, agent_id, rows):
    live = set(session.scalars(select(Finding.fingerprint).where(Finding.version_id == version_id, Finding.agent == agent_id)))
    found = set(rows)
    return {"live": len(live), "new": len(found - live), "gone": len(live - found), "same": len(found & live)}


def _topological(graph):
    before = workflow._predecessors(graph)
    order, done = [], set()
    remaining = [n["id"] for n in graph["nodes"]]
    while remaining:
        ready = [i for i in remaining if all(p in done for p in before[i])]
        if not ready:                      # a validated graph has no loop; keep going rather than spin
            ready = remaining[:1]
        for i in ready:
            order.append(i)
            done.add(i)
            remaining.remove(i)
    return order, before


def _custom(session, project, version_id, node):
    def before_request():
        if os.environ.get("GEMINI_VISION") != "1":
            raise ValueError("Custom AI checks need model access (GEMINI_VISION=1) or an earlier answer in the cache.")
        budget.check_before_run(session)

    data, evidence = custom_checks.collect(session, project.id, version_id, node["reads"])
    model = jobs._model_for(project.jurisdiction_id, project.id, version_id, "workflow_test", timeout_ms=45000, before_request=before_request)
    return custom_checks.evaluate(model, node, version_id, data, evidence)


def simulate(session, project, version_id, graph):
    """Each step's outcome on the application, in dependency order. Writes nothing."""
    by_id = {n["id"]: n for n in graph["nodes"]}
    order, before = _topological(graph)
    outcomes = workflow_conditions.outcomes(session, project, graph)
    gates = workflow_conditions.targets(graph)
    steps = {}
    for node_id in order:
        node = by_id[node_id]
        kind = node["type"]
        step = {"node_id": node_id, "kind": kind, "title": node.get("title") or node_id, "after": before[node_id], "result": {}, "error": None}
        steps[node_id] = step
        stopped = [p for p in before[node_id] if steps[p]["status"] in ("failed", "blocked")]
        gate = gates.get(node_id)
        if kind == "condition":
            step["status"], step["result"] = "done", outcomes.get(node_id, {})
        elif stopped:
            step["status"], step["result"] = "blocked", {"blocked_by": stopped[0]}
        elif gate and outcomes.get(gate, {}).get("outcome") == "not_matched":
            step["status"], step["result"] = "skipped", {"condition_id": gate, "outcome": "not_matched"}
        elif kind == "human":
            step["status"], step["result"] = "would_wait", {"queue": node["queue"]}
        elif kind == "notify":
            mails = workflow_notify.emails(session, project, node, step["title"])
            step["status"] = "would_send"
            step["result"] = {"target": node["target"], "queue": node.get("queue") or None, "count": len(mails),
                              "emails": [{"to": email, "name": c["name"], "subject": c["subject"]} for email, c in mails[:MAX_EMAILS]]}
        else:
            agent_id = node["agent"] if kind == "agent" else node_id
            try:
                if kind == "agent":
                    found = agents.REGISTRY[agent_id]().run(Context(session, version_id), {})
                else:
                    found = _custom(session, project, version_id, node)
                rows, dropped = jobs.collect_findings(found)
                step["status"] = "done"
                step["result"] = {"findings": len(rows), "dropped_no_evidence": dropped, **_compare(session, version_id, agent_id, rows),
                                  "items": [_finding(f) for f in list(rows.values())[:MAX_FINDINGS]]}
            except Exception as e:
                session.rollback()
                step["status"], step["error"] = "failed", str(e)[:500] or e.__class__.__name__
    shown = [steps[n["id"]] for n in graph["nodes"]]
    counts = {}
    for s in shown:
        counts[s["status"]] = counts.get(s["status"], 0) + 1
    summary = {"steps": counts, "findings": sum(s["result"].get("findings", 0) for s in shown),
               "new": sum(s["result"].get("new", 0) for s in shown), "gone": sum(s["result"].get("gone", 0) for s in shown),
               "emails": sum(s["result"].get("count", 0) for s in shown if s["kind"] == "notify")}
    return {"project_name": project.name, "steps": shown, "summary": summary}


# ---------- routes ----------

def register(app, need, get_session):
    ctx_dep = permit_config.county_ctx(need, get_session)
    manage = ctx_dep("config.manage")
    path = "/permit-types/{key}/workflow-tests"

    @app.get(path + "/samples")
    def samples_route(key: str, ctx=Depends(manage)):
        """Applications a test can run on (their plans have been read)."""
        permit_config._type(ctx.session, key)
        return samples(ctx.session)

    @app.post(path + "/estimate")
    def estimate_route(key: str, body: TestIn, ctx=Depends(manage)):
        """How many model requests the test may send, and the county budget. Changes nothing."""
        return estimate(ctx, key, body)

    @app.post(path, status_code=202)
    def start_route(key: str, body: TestIn, ctx=Depends(manage)):
        """Start a test of the working copy on an application. 409 while another test of this permit type runs."""
        return start(ctx, key, body)

    @app.get(path)
    def list_route(key: str, ctx=Depends(manage)):
        """The permit type's recent tests, newest first (without their step details)."""
        permit = permit_config._type(ctx.session, key)
        _expire(ctx.session, permit.id)
        ctx.session.commit()
        rows = ctx.session.scalars(select(WorkflowTest).where(WorkflowTest.permit_type_id == permit.id)
                                   .order_by(WorkflowTest.created_at.desc()).limit(KEEP)).all()
        return [_shown(t, full=False) for t in rows]

    @app.get(path + "/{test_id}")
    def read_route(key: str, test_id: str, ctx=Depends(manage)):
        permit = permit_config._type(ctx.session, key)
        _expire(ctx.session, permit.id)
        ctx.session.commit()
        test = ctx.session.get(WorkflowTest, test_id)
        if test is None or test.permit_type_id != permit.id:
            raise HTTPException(404, "Test not found")
        return _shown(test)
