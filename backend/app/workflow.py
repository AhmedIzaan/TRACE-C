"""The workflow runner (T5.1, F6, F8, F9; ARCHITECTURE §8): our own small runner on Postgres and RQ.

A **template** is a JSON graph of steps and `{from, to}` edges. An `agent` runs a registered check, a `human` waits for a person,
and a root `condition` reads the pinned permit form to control automatic checks. A node starts when every
node with an edge into it is done (or skipped); nodes with nothing before them start with the run.

A **run** (`workflow_runs`) is one template on one version of an application. It keeps a snapshot of the graph (F8), so editing a template
never changes a run that started. A **step run** (`step_runs`) is one node's state: pending → queued → running → done | failed, or
pending → waiting (a person) → done. Starting: when staff accept the submission into review, or by hand ("run again", F9: the current
run is cancelled and a new one starts; the agents' old findings are replaced, never duplicated).

Safe to repeat: a machine step is a RQ job (`run_step`) that claims its row under a lock and does nothing if it is not `queued`, so a job
delivered twice runs once. The agent replaces its own findings for the version in one transaction, so a rerun after a crash leaves no
duplicates. A step that raises is tried again up to MAX_ATTEMPTS; then it is `failed`, its followers stay `pending`, and the run is `failed`
until someone retries the step. The scheduler's `recover_stale` puts back a step whose worker died (`running` too long) or whose job
was lost (`queued` too long).

Callers commit, then call `dispatch` with the ids the function returned (a rolled-back change must not enqueue a job).
"""
import json
import logging
import re
import traceback
from datetime import date, timedelta

from fastapi import HTTPException
from redis import Redis
from rq import Queue
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from pipeline import agents

from . import activity, config, county_settings, custom_checks, jsonlogic, settingscontent, states, workflow_conditions, workflow_notify
from .db import Session, use_jurisdiction
from .models import Project, StepRun, Version, WorkflowRun, now

log = logging.getLogger("workflow")

QUEUE = "workflow"
DEFAULT_TEMPLATE = "one_reviewer"
EDITABLE_TEMPLATES = ("one_reviewer", "structural_geotech")
MAX_NODES = 100
MAX_ATTEMPTS = 3
STALE_RUNNING = timedelta(minutes=15)
STALE_QUEUED = timedelta(minutes=5)
TYPES = ("agent", "human", "condition", "custom", "notify")


# ---------- templates ----------

def validate(graph):
    """The problems of a template graph, as a list of sentences (empty: it is fine)."""
    errors = []
    nodes, edges = graph.get("nodes"), graph.get("edges", [])
    if not isinstance(nodes, list) or not nodes:
        return ["The workflow has no steps."]
    if len(nodes) > MAX_NODES:
        return [f"A workflow may have at most {MAX_NODES} steps."]
    ids = [n.get("id") for n in nodes]
    if any(not isinstance(i, str) or not i or len(i) > 60 for i in ids):
        errors.append("Every step needs an id of 1 to 60 characters.")
    if len(set(ids)) != len(ids):
        errors.append("Two steps have the same id.")
    for n in nodes:
        kind = n.get("type")
        if kind not in TYPES:
            errors.append(f"Step {n.get('id')!r}: type must be one of {', '.join(TYPES)}.")
        elif kind == "agent" and n.get("agent") not in agents.REGISTRY:
            errors.append(f"Step {n.get('id')!r}: there is no agent {n.get('agent')!r}.")
        elif kind == "custom" and not custom_checks.valid(n):
            errors.append(f"Step {n.get('id')!r}: enter an instruction and choose approved data reads.")
        elif kind == "notify" and not workflow_notify.valid(n):
            errors.append(f"Step {n.get('id')!r}: choose a recipient target, subject, and message.")
        elif kind == "human" and not n.get("queue"):
            errors.append(f"Step {n.get('id')!r}: a human step needs a queue.")
        elif kind == "condition" and jsonlogic.check(n.get("rule")):
            errors.append(f"Step {n.get('id')!r}: a condition needs a valid rule.")
    known = set(ids)
    pairs = []
    for e in edges if isinstance(edges, list) else []:
        a, b = e.get("from"), e.get("to")
        if a not in known or b not in known:
            errors.append(f"An edge names a step that does not exist ({a!r} to {b!r}).")
        elif a == b:
            errors.append(f"Step {a!r} cannot come before itself.")
        else:
            pairs.append((a, b))
    if not errors and _has_cycle(ids, pairs):
        errors.append("The steps form a loop: a step cannot wait for itself.")
    return errors


def _has_cycle(ids, pairs):
    after = {i: [] for i in ids}
    indegree = dict.fromkeys(ids, 0)
    for a, b in pairs:
        after[a].append(b)
        indegree[b] += 1
    ready = [i for i in ids if indegree[i] == 0]
    seen = 0
    while ready:
        i = ready.pop()
        seen += 1
        for j in after[i]:
            indegree[j] -= 1
            if indegree[j] == 0:
                ready.append(j)
    return seen != len(ids)


def template(key):
    """A template's graph from `config/workflows/<key>.json`, or None."""
    if not isinstance(key, str) or not key.replace("_", "").isalnum():
        return None
    path = config.CONFIG_DIR / "workflows" / f"{key}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


QUEUE_NAME = re.compile(r"[a-z0-9_]{1,60}")


def effective(template_key, overrides=None):
    """(graph, problems): the template with a county's choices applied. `overrides`: {"agents": {agent id: false} turns an agent's steps off,
    "queues": {human step id: queue name} moves a person's step to another queue}. Turning a step off removes it and its edges. Problems are
    sentences; the graph is None when the template is unknown or the result is not valid."""
    overrides = overrides or {}
    graph = template(template_key)
    if graph is None:
        return None, [f"There is no workflow {template_key!r}."]
    problems = []
    off = {a for a, on in (overrides.get("agents") or {}).items() if on is False}
    for a in (overrides.get("agents") or {}):
        if a not in agents.REGISTRY:
            problems.append(f"There is no agent {a!r}.")
    by_id = {n["id"]: n for n in graph["nodes"]}
    queues = overrides.get("queues") or {}
    for node_id, queue in queues.items():
        if node_id not in by_id or by_id[node_id]["type"] != "human":
            problems.append(f"{node_id!r} is not a person's step of this workflow.")
        elif not isinstance(queue, str) or not QUEUE_NAME.fullmatch(queue):
            problems.append(f"The queue of {node_id!r} is 1 to 60 lower-case letters, digits or underscores.")
    if problems:
        return None, problems
    drop = {n["id"] for n in graph["nodes"] if n["type"] == "agent" and n["agent"] in off}
    graph = {**graph,
             "nodes": [{**n, "queue": queues[n["id"]]} if n["type"] == "human" and n["id"] in queues else n for n in graph["nodes"] if n["id"] not in drop],
             "edges": [e for e in graph.get("edges", []) if e["from"] not in drop and e["to"] not in drop]}
    problems = validate(graph)
    return (None if problems else graph), problems


def configured(session, project):
    """(template key, choices) from the `workflow` setting of the configuration version the application is pinned to (F8); the defaults without one."""
    from .models import ConfigVersion
    version = session.get(ConfigVersion, project.config_version_id) if project.config_version_id else None
    setting = ((version.content or {}).get("settings") or {}).get("workflow") if version else None
    setting = setting if isinstance(setting, dict) else {}
    return setting.get("template") or DEFAULT_TEMPLATE, setting


def template_keys():
    return sorted(p.stem for p in (config.CONFIG_DIR / "workflows").glob("*.json"))


# ---------- running ----------

def _predecessors(graph):
    before = {n["id"]: [] for n in graph["nodes"]}
    for e in graph.get("edges", []):
        before[e["to"]].append(e["from"])
    return before


def _lock(session, run):
    """Take the run's row lock (one change to a run at a time) and reload it with its steps."""
    session.execute(select(WorkflowRun.id).where(WorkflowRun.id == run.id).with_for_update())
    session.refresh(run)
    session.expire(run, ["steps"])


def advance(session, run):
    """Start whatever can start, run ready notifications inline, and close the run when it is over. Returns the ids of the steps newly `queued`
    (to `dispatch` after the commit). Does not commit."""
    _lock(session, run)
    if run.status != "running":
        return []
    steps = {s.node_id: s for s in run.steps}
    by_id = {n["id"]: n for n in run.graph["nodes"]}
    before = _predecessors(run.graph)
    gates = workflow_conditions.targets(run.graph)
    skipped = {target: gate for target, gate in gates.items()
               if steps[target].status == "pending" and steps[gate].result.get("outcome") == "not_matched"}
    queued = []
    # A skipped step still waits for its own prerequisites, and a ready notify completes inline; loop so followers advance together.
    while True:
        progressed = False
        for target in [t for t in skipped if all(steps[p].status in ("done", "skipped") for p in before[t])]:
            step = steps[target]
            step.status, step.finished_at = "skipped", now()
            step.result = {**(step.result or {}), "condition_id": skipped.pop(target), "outcome": "not_matched"}
            progressed = True

        for node_id, step in steps.items():
            if step.status != "pending":
                continue
            earlier = [steps[p] for p in before[node_id]]
            if not all(p.status in ("done", "skipped") for p in earlier):
                continue
            if step.kind == "agent":
                step.status, step.queued_at = "queued", now()
                queued.append(step.id)
            elif step.kind == "human":
                step.status, step.started_at = "waiting", now()
                step.due_on = due_on(session, run)
            elif step.kind == "notify":
                result = workflow_notify.send(session, run, step, by_id[node_id])
                moment = now()
                step.status, step.started_at, step.finished_at, step.result = "done", moment, moment, result
                activity.record(session, None, "workflow.notify_sent", project_id=run.project_id, version_id=run.version_id,
                                target=("step_run", step.id),
                                payload={"step": step.node_id, "target": result["target"], "queued": result["queued"],
                                         **({"queue": result["queue"]} if "queue" in result else {})})
                progressed = True
        if not progressed:
            break

    states = [s.status for s in steps.values()]
    if all(s in ("done", "skipped") for s in states):
        _close(session, run, "done")
    elif "failed" in states and not any(s in ("queued", "running", "waiting") for s in states):
        _close(session, run, "failed")
    return queued


def round_of(version_number):
    """The review round a version starts: the first submission is the first review; every later version answers a corrections letter."""
    return "first_review" if version_number <= 1 else "resubmittal"


def due_on(session, run, start=None):
    """The date a person's step of `run` is due, by the county's review due days for the permit type and round (T5.4, I9); None when none are set."""
    project, version = session.get(Project, run.project_id), session.get(Version, run.version_id)
    return settingscontent.due_date_for(county_settings.content_now(session), project.permit_type, round_of(version.number), start or now())


def _close(session, run, status):
    run.status, run.finished_at = status, now()
    activity.record(session, None, f"workflow.{status}", project_id=run.project_id, version_id=run.version_id, target=("workflow_run", run.id),
                    payload={"template": run.template_key, "steps": {s.node_id: s.status for s in run.steps}})


def start(session, who, project, version_id, template_key=None, *, replace=False):
    """Start a run on a version: the template named, or else the one the application's permit type is configured with (and that county's choices:
    agents off, queues; none when a template is named by hand). `replace`: cancel the version's running run first ("run again", F9); without it a version with a
    running run is refused (409). Returns (run, ids to dispatch). Does not commit."""
    if template_key is None:
        template_key, choices = configured(session, project)
    else:
        choices = {}
    if "graph" in choices:
        # This graph was validated at publication and belongs to the pinned configuration.
        graph = choices["graph"]
        problems = validate(graph)
    else:
        if template(template_key) is None:
            raise HTTPException(404, "There is no such workflow.")
        graph, problems = effective(template_key, choices)
    if problems:
        raise HTTPException(422, {"message": "The workflow cannot run.", "errors": problems})
    outcomes = workflow_conditions.outcomes(session, project, graph)
    running = session.scalars(select(WorkflowRun).where(WorkflowRun.version_id == version_id, WorkflowRun.status == "running").with_for_update()).first()
    if running is not None:
        if not replace:
            raise HTTPException(409, "A workflow is already running for this version.")
        cancel(session, who, running)
    run = WorkflowRun(project_id=project.id, version_id=version_id, template_key=template_key, graph=graph,
                      started_by=who.user.id if who is not None else None)
    session.add(run)
    try:
        session.flush()
    except IntegrityError:
        session.rollback()
        raise HTTPException(409, "A workflow is already running for this version.") from None
    for n in graph["nodes"]:
        result = outcomes.get(n["id"])
        evaluated_at = now() if result is not None else None
        queue = (n.get("queue") or None) if (n["type"] == "human" or (n["type"] == "notify" and n.get("target") == "queue")) else None
        base_result = {"target": n["target"]} if n["type"] == "notify" else {}
        session.add(StepRun(run_id=run.id, node_id=n["id"], kind="agent" if n["type"] == "custom" else n["type"],
                            agent=n["id"] if n["type"] == "custom" else n.get("agent"), queue=queue,
                            title=n.get("title") or n.get("agent") or n["id"], status="done" if result is not None else "pending",
                            result=result or base_result, started_at=evaluated_at, finished_at=evaluated_at))
    session.flush()
    activity.record(session, who, "workflow.started", project_id=project.id, version_id=version_id, target=("workflow_run", run.id),
                    payload={"template": template_key, "steps": len(graph["nodes"]), "replaced": bool(running),
                             **({"conditions": outcomes} if outcomes else {})})
    queued = advance(session, run)
    return run, queued


def cancel(session, who, run):
    """Stop a running run: steps that have not finished are `skipped`; a job already running finishes but its result is ignored."""
    _lock(session, run)
    if run.status != "running":
        return
    for s in run.steps:
        if s.status in ("pending", "queued", "waiting"):
            s.status, s.finished_at = "skipped", now()
    run.status, run.finished_at = "cancelled", now()
    activity.record(session, who, "workflow.cancelled", project_id=run.project_id, version_id=run.version_id, target=("workflow_run", run.id),
                    payload={"template": run.template_key})
    session.flush()


def complete_human(session, who, step):
    """A person finishes a human step. Returns the ids to dispatch. Does not commit."""
    run = session.get(WorkflowRun, step.run_id)
    states.need_open(session.get(Project, run.project_id))
    _lock(session, run)
    session.refresh(step)
    if run.status != "running" or step.kind != "human" or step.status != "waiting":
        raise HTTPException(409, "This step is not waiting for a person.")
    step.status, step.finished_at = "done", now()
    activity.record(session, who, "workflow.step_completed", project_id=run.project_id, version_id=run.version_id, target=("step_run", step.id),
                    payload={"step": step.node_id, "title": activity.clip(step.title)})
    return advance(session, run)


def retry(session, who, step):
    """Try a failed machine step again (its run goes back to running). Returns the ids to dispatch. Does not commit."""
    run = session.get(WorkflowRun, step.run_id)
    _lock(session, run)
    session.refresh(step)
    if step.status != "failed":
        raise HTTPException(409, "Only a failed step can be tried again.")
    other = session.scalars(select(WorkflowRun.id).where(WorkflowRun.version_id == run.version_id, WorkflowRun.status == "running", WorkflowRun.id != run.id)).first()
    if other or run.status == "cancelled":
        raise HTTPException(409, "This run is over: start a new one.")
    step.status, step.attempts, step.error, step.finished_at = "pending", 0, None, None
    run.status, run.finished_at = "running", None
    activity.record(session, who, "workflow.step_retried", project_id=run.project_id, version_id=run.version_id, target=("step_run", step.id),
                    payload={"step": step.node_id})
    session.flush()
    return advance(session, run)


def describe(run):
    """A run and its steps as the API shows them. `after` lists the steps a step waits for."""
    before = _predecessors(run.graph)
    return {"id": run.id, "template": run.template_key, "name": run.graph.get("name"), "status": run.status, "version_id": run.version_id,
            "created_at": run.created_at, "finished_at": run.finished_at,
            "steps": [{"id": s.id, "node_id": s.node_id, "kind": s.kind, "agent": s.agent, "title": s.title, "queue": s.queue, "status": s.status,
                       "attempts": s.attempts, "error": s.error, "result": s.result, "after": before.get(s.node_id, []), "assignee_user_id": s.assignee_user_id,
                       "due_on": s.due_on, "overdue": bool(s.due_on and s.status == "waiting" and s.due_on < now().date()),
                       "started_at": s.started_at, "finished_at": s.finished_at} for s in run.steps]}


def latest(session, project_id):
    """The application's newest run, or None."""
    return session.scalars(select(WorkflowRun).where(WorkflowRun.project_id == project_id).order_by(WorkflowRun.created_at.desc()).limit(1)).first()


def dispatch(jurisdiction_id, step_ids):
    """Put machine steps on the queue (after the commit that made them `queued`)."""
    if not step_ids:
        return
    queue = Queue(QUEUE, connection=Redis.from_url(config.REDIS_URL))
    for step_id in step_ids:
        queue.enqueue("app.workflow.run_step", step_id, jurisdiction_id, job_timeout=3600)


def run_step(step_id, jurisdiction_id):
    """The RQ job: run one machine step. Does nothing unless the step is `queued` (a job delivered twice, a cancelled run)."""
    from . import jobs      # here, not at the top: jobs imports a lot, and the API process does not need it to import this module
    with use_jurisdiction(jurisdiction_id), Session() as session:
        step = session.scalars(select(StepRun).where(StepRun.id == step_id).with_for_update()).one_or_none()
        if step is None or step.status != "queued":
            return
        run = session.get(WorkflowRun, step.run_id)
        step.status, step.attempts, step.started_at = "running", step.attempts + 1, now()
        session.commit()
        try:
            if step.agent.startswith("custom_"):
                node = next(n for n in run.graph["nodes"] if n["id"] == step.node_id)
                result = jobs.run_custom_check(session, run, step, node)
            else:
                result = jobs.run_agent(session, run.project_id, run.version_id, step.agent, step.id)
        except Exception as error:
            session.rollback()
            message = "".join(traceback.format_exception_only(error)).strip()
            log.warning("workflow step %s failed (attempt %s): %s", step_id, step.attempts, message)
            _failed(session, jurisdiction_id, step_id, message)
            return
        session.refresh(step)
        session.refresh(run)
        if step.status != "running":          # something else changed the step meanwhile: leave it as it is
            session.commit()
            return
        step.status, step.result, step.error, step.finished_at = "done", result, None, now()
        activity.record(session, None, "workflow.step_finished", project_id=run.project_id, version_id=run.version_id, target=("step_run", step.id),
                        payload={"step": step.node_id, "agent": step.agent, "findings": result["findings"]})
        queued = advance(session, run)
        session.commit()
    dispatch(jurisdiction_id, queued)


def _failed(session, jurisdiction_id, step_id, message):
    step = session.get(StepRun, step_id)
    run = session.get(WorkflowRun, step.run_id)
    _lock(session, run)
    session.refresh(step)
    if step.status != "running":
        return
    queued = []
    step.error = message[:2000]
    if not (step.agent or "").startswith("custom_") and step.attempts < MAX_ATTEMPTS:
        step.status, step.queued_at = "queued", now()
        queued = [step.id]
    else:
        step.status, step.finished_at = "failed", now()
        activity.record(session, None, "workflow.step_failed", project_id=run.project_id, version_id=run.version_id, target=("step_run", step.id),
                        payload={"step": step.node_id, "agent": step.agent, "attempts": step.attempts, "error": activity.clip(message, 300)})
        queued = advance(session, run)
    session.commit()
    dispatch(jurisdiction_id, queued)


# ---------- the scheduler's tasks ----------

def mark_overdue():
    """Log `task.overdue` once for each waiting person's step whose due date has passed (T5.4). The screens compute overdue themselves from `due_on`;
    this is the record (and what a later notification hangs on). Looks at every county."""
    with Session() as session:
        counties = [r[0] for r in session.execute(text("select id from jurisdictions"))]
    for jurisdiction_id in counties:
        with use_jurisdiction(jurisdiction_id), Session() as session:
            late = session.scalars(select(StepRun).where(StepRun.kind == "human", StepRun.status == "waiting", StepRun.due_on < now().date(),
                                                         StepRun.overdue_noted_at.is_(None)).with_for_update(skip_locked=True)).all()
            for step in late:
                run = session.get(WorkflowRun, step.run_id)
                if run.status != "running":
                    continue
                step.overdue_noted_at = now()
                activity.record(session, None, "task.overdue", project_id=run.project_id, version_id=run.version_id, target=("step_run", step.id),
                                payload={"step": step.node_id, "queue": step.queue, "due_on": step.due_on.isoformat(), "assignee": step.assignee_user_id})
                from . import reminders           # here: reminders reads settings and members, which import this module
                reminders.notify_overdue(session, step, run)         # the people who have it are told, once: this is the once (T5.4)
            session.commit()


def recover_stale():
    """Put back steps a worker lost: `running` for over STALE_RUNNING (the worker died) and `queued` for over STALE_QUEUED (the job was lost).
    A step that has used up its attempts is failed instead. Looks at every county."""
    with Session() as session:
        counties = [r[0] for r in session.execute(text("select id from jurisdictions"))]
    for jurisdiction_id in counties:
        again = []
        with use_jurisdiction(jurisdiction_id), Session() as session:
            cut_running, cut_queued = now() - STALE_RUNNING, now() - STALE_QUEUED
            stale = session.scalars(select(StepRun).where(
                ((StepRun.status == "running") & (StepRun.started_at < cut_running)) | ((StepRun.status == "queued") & (StepRun.queued_at < cut_queued))
            ).with_for_update(skip_locked=True)).all()
            for step in stale:
                run = session.get(WorkflowRun, step.run_id)
                if run.status != "running":
                    continue
                if step.status == "running" and step.attempts >= MAX_ATTEMPTS:
                    step.status, step.finished_at, step.error = "failed", now(), "The worker stopped while running this step."
                    again += advance(session, run)
                else:
                    step.status, step.queued_at = "queued", now()
                    again.append(step.id)
            session.commit()
        dispatch(jurisdiction_id, again)
