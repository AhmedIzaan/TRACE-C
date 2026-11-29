"""Permit types and their configuration versions (T2.1; B3, D2, F8): what a county edits in the app to say what it accepts.

A **permit type** (`permit_types`: a snake_case `key`, a name, `active`) has **config versions** (`config_versions`): zero or one
`draft` and any number of `published` versions, numbered 1, 2, ... A draft is edited freely; **publishing** turns it into the
next version and moves `permit_types.current_version_id` to it. A published version never changes (a database trigger refuses it)
and an application pins the one it started with (`projects.config_version_id`, `pin()`), so a later change never alters an
application already under way. What a version holds, and how it is checked: `app/configcontent.py`.

The routes are written once (`register`) and added twice:
- for the county (`/permit-types...`, `/config-templates`): `config.read` (admin, review lead, reviewer, and the platform root under a
  support grant, read only) and `config.manage` (county admin);
- for the platform root (`/platform/counties/{county_id}/permit-types...`): the root, once it passed the second factor, may read and
  write any county's configuration at any time (founders' decision: configuration is not application data; it still opens no
  application without a support grant). Every root write goes to the platform audit log, and to the county's activity with
  `actor_kind` `platform`.

Every write records activity (`permit_type.created`, `permit_type.updated`, `config.draft_saved`, `config.draft_discarded`,
`config.published`) in the same transaction. Nothing here is read by intake or completeness yet (T2.3). `validate-answers` only reads: it
checks answers against a version's form (`app/formschema.py`, T2.2).
"""
import copy
import re
from dataclasses import dataclass

from fastapi import Depends, HTTPException, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import defer

from . import activity, audit, auth, authz, configcontent, formschema
from .db import Session, current_jurisdiction
from .models import ConfigVersion, Jurisdiction, PermitType, User, now


class CreateIn(BaseModel):
    key: str | None = None
    name: str | None = None
    template: str | None = None


class PatchIn(BaseModel):
    name: str | None = None
    active: bool | None = None


class DraftIn(BaseModel):
    content: dict
    expected: str | None = None


class WorkflowPreviewIn(BaseModel):
    workflow: dict | None = None


class AnswersIn(BaseModel):
    answers: dict
    form: dict | None = None        # the form being edited (preview): checked and used instead of the stored one


@dataclass
class Ctx:
    """What a route works with: the county's session, who is acting (an `authz.Access`) and, for the platform root, the root and its address."""
    session: object
    who: authz.Access
    root: User | None = None
    ip: str | None = None


def invalid(problems, message="The configuration has errors."):
    return HTTPException(422, {"message": message, "errors": problems})


def _log(ctx, event, target, payload):
    """Activity row in the county (and, for the platform root, the platform audit log), in the caller's transaction."""
    activity.record(ctx.session, ctx.who, event, target=target, payload=payload, actor_kind="platform" if ctx.root else None)
    if ctx.root:
        audit.record(ctx.session, event, actor=ctx.root.id, target=("jurisdiction", ctx.who.jurisdiction_id), ip=ctx.ip, payload=payload)


# ---------- reading ----------

def _type(session, key):
    pt = session.scalar(select(PermitType).where(PermitType.key == key))
    if pt is None:
        raise HTTPException(404, "Permit type not found")
    return pt


def _lock_type(session, key):
    pt = session.scalar(select(PermitType).where(PermitType.key == key).with_for_update())
    if pt is None:
        raise HTTPException(404, "Permit type not found")
    return pt


def _check_revision(expected, version):
    if expected is None:
        return
    actual = f"{version.state}:{version.id}:{version.content_sha256}" if version else "empty"
    if expected != actual:
        raise HTTPException(409, "This permit type changed since you opened it. Reload before saving or publishing.")


def _check_content(ctx, content):
    from . import workflow_editor

    return configcontent.check(content, workflow_queues=workflow_editor.queues_for(ctx.session))


def _names(session, ids):
    ids = {i for i in ids if i}
    return {u.id: u.name for u in session.scalars(select(User).where(User.id.in_(ids)))} if ids else {}


def _summary(v, names):
    return {"id": v.id, "number": v.number, "state": v.state, "content_sha256": v.content_sha256, "created_at": v.created_at,
            "updated_at": v.updated_at, "published_at": v.published_at, "used_at": v.used_at,
            "created_by": names.get(v.created_by), "published_by": names.get(v.published_by)}


def _full(v, names):
    return {**_summary(v, names), "content": v.content}


def _versions(session, pt):
    return session.scalars(select(ConfigVersion).where(ConfigVersion.permit_type_id == pt.id).order_by(ConfigVersion.number.desc())).all()


def detail(session, pt):
    rows = _versions(session, pt)
    names = _names(session, [r.created_by for r in rows] + [r.published_by for r in rows])
    current = next((r for r in rows if r.id == pt.current_version_id), None)
    draft = next((r for r in rows if r.state == "draft"), None)
    return {"id": pt.id, "key": pt.key, "name": pt.name, "active": pt.active, "created_at": pt.created_at,
            "current": _full(current, names) if current else None, "draft": _full(draft, names) if draft else None,
            "versions": [_summary(r, names) for r in rows if r.state == "published"]}


def list_types(ctx):
    types = ctx.session.scalars(select(PermitType).order_by(PermitType.name, PermitType.key)).all()
    versions = ctx.session.scalars(select(ConfigVersion).options(defer(ConfigVersion.content))).all()
    by_id = {v.id: v for v in versions}
    out = []
    for pt in types:
        current = by_id.get(pt.current_version_id)
        draft = next((v for v in versions if v.permit_type_id == pt.id and v.state == "draft"), None)
        out.append({"id": pt.id, "key": pt.key, "name": pt.name, "active": pt.active,
                    "current": {"number": current.number, "published_at": current.published_at} if current else None,
                    "draft": {"number": draft.number, "updated_at": draft.updated_at} if draft else None})
    return out


def list_templates(ctx):
    return [{"key": t["key"], "name": t["name"], "description": t["description"], "slots": len(t["content"]["slots"])}
            for t in configcontent.templates().values()]


def get_type(ctx, key):
    return detail(ctx.session, _type(ctx.session, key))


def get_version(ctx, key, number):
    pt = _type(ctx.session, key)
    v = ctx.session.scalar(select(ConfigVersion).where(ConfigVersion.permit_type_id == pt.id, ConfigVersion.number == number,
                                                       ConfigVersion.state == "published"))
    if v is None:
        raise HTTPException(404, "Version not found")
    return pt, v


def read_version(ctx, key, number):
    pt, v = get_version(ctx, key, number)
    return {**_full(v, _names(ctx.session, [v.created_by, v.published_by])), "key": pt.key, "name": pt.name}


def export_version(ctx, key, number):
    pt, v = get_version(ctx, key, number)
    return Response(configcontent.export_yaml(pt.key, pt.name, v.number, v.content), media_type="text/yaml; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{pt.key}-v{v.number}.yaml"'})


def validate_answers(ctx, key, number, body):
    """Check `body.answers` against a form: the one given (preview of an unsaved edit), else version `number`, else the draft, else the
    current version. {ok, errors: [{path, message}], source: {state, number} | null}. The same function applications use (formschema.validate)."""
    pt = _type(ctx.session, key)
    source = None
    if body.form is not None:
        problems = configcontent.check({"form": body.form, "slots": [], "settings": {}})
        if problems:
            raise invalid(problems, "The form has errors.")
        form = body.form
    else:
        if number is not None:
            v = get_version(ctx, key, number)[1]
        else:
            v = ctx.session.scalar(select(ConfigVersion).where(ConfigVersion.permit_type_id == pt.id, ConfigVersion.state == "draft"))
            v = v or (ctx.session.get(ConfigVersion, pt.current_version_id) if pt.current_version_id else None)
        if v is None:
            raise HTTPException(409, f"{pt.name} has no form yet.")
        form, source = v.content["form"], {"state": v.state, "number": v.number}
        problems = formschema.check(form)
        if problems:
            raise invalid(problems, "This version's form is outside what forms support. Fix it in the Form tab first.")
    if len(configcontent.canonical(body.answers)) > formschema.MAX_ANSWER_BYTES:
        raise HTTPException(422, f"The answers are over {formschema.MAX_ANSWER_BYTES // 1000} KB.")
    errors = formschema.validate(form, body.answers)
    return {"ok": not errors, "errors": errors, "source": source}


# ---------- writing ----------

def _name(value):
    value = (value or "").strip()
    if not 0 < len(value) <= 200:
        raise HTTPException(422, "Enter the permit type's name (up to 200 characters).")
    return value


def _key(value):
    value = (value or "").strip()
    if not re.fullmatch(configcontent.KEY, value):
        raise HTTPException(422, "The key is 2-60 characters: lower-case letters, digits and underscores, starting with a letter.")
    return value


def _new_draft(ctx, pt, content):
    number = (ctx.session.scalar(select(func.max(ConfigVersion.number)).where(ConfigVersion.permit_type_id == pt.id)) or 0) + 1
    draft = ConfigVersion(permit_type_id=pt.id, number=number, state="draft", content=content, content_sha256=configcontent.sha256(content),
                          created_by=ctx.who.user.id)
    ctx.session.add(draft)
    ctx.session.flush()
    return draft


def create_type(ctx, body):
    """A new permit type with a first draft: from a starter template, or blank (key and name needed)."""
    if body.template:
        template = configcontent.templates().get(body.template)
        if template is None:
            raise HTTPException(422, f"There is no starter template {body.template!r}.")
        key, name, content = _key(body.key or template["key"]), _name(body.name or template["name"]), copy.deepcopy(template["content"])
    else:
        key, name, content = _key(body.key), _name(body.name), configcontent.blank()
    if ctx.session.scalar(select(PermitType.id).where(PermitType.key == key)):
        raise HTTPException(409, f"This county already has a permit type with the key {key!r}.")
    pt = PermitType(key=key, name=name)
    ctx.session.add(pt)
    try:
        ctx.session.flush()
    except IntegrityError:
        ctx.session.rollback()
        raise HTTPException(409, f"This county already has a permit type with the key {key!r}.")
    draft = _new_draft(ctx, pt, content)
    _log(ctx, "permit_type.created", ("permit_type", pt.id),
         {"key": key, "name": activity.clip(name), "template": body.template, "version": draft.number})
    ctx.session.commit()
    return detail(ctx.session, pt)


def import_type(ctx, text):
    """A permit type from a YAML document (an export): new, or a new draft on the county's permit type with that key."""
    try:
        doc = configcontent.document(text)
    except ValueError as e:
        raise HTTPException(422, str(e))
    problems = _check_content(ctx, doc["content"])
    if problems:
        raise invalid(problems, "The file's configuration has errors.")
    pt = ctx.session.scalar(select(PermitType).where(PermitType.key == doc["key"]))
    if pt is None:
        pt = PermitType(key=doc["key"], name=doc["name"])
        ctx.session.add(pt)
        try:
            ctx.session.flush()
        except IntegrityError:
            ctx.session.rollback()
            raise HTTPException(409, f"This county already has a permit type with the key {doc['key']!r}.")
        created = True
    else:
        if ctx.session.scalar(select(ConfigVersion.id).where(ConfigVersion.permit_type_id == pt.id, ConfigVersion.state == "draft")):
            raise HTTPException(409, f"{pt.name} already has a draft. Publish or discard it first.")
        created = False
    draft = _new_draft(ctx, pt, doc["content"])
    _log(ctx, "permit_type.created" if created else "config.draft_saved", ("permit_type", pt.id) if created else ("config_version", draft.id),
         {"key": pt.key, "version": draft.number, "imported": True, "sha": draft.content_sha256[:12]})
    ctx.session.commit()
    return detail(ctx.session, pt)


def patch_type(ctx, key, body):
    pt = _type(ctx.session, key)
    changes = {}
    if "name" in body.model_fields_set:
        changes["name"] = _name(body.name)
    if "active" in body.model_fields_set:
        if body.active is None:
            raise HTTPException(422, "active is true or false.")
        changes["active"] = body.active
    if not changes:
        raise HTTPException(422, "Nothing to change.")
    changes = {k: v for k, v in changes.items() if getattr(pt, k) != v}
    for k, v in changes.items():
        setattr(pt, k, v)
    if changes:
        _log(ctx, "permit_type.updated", ("permit_type", pt.id), {"key": pt.key, **{k: activity.clip(v) for k, v in changes.items()}})
    ctx.session.commit()
    return detail(ctx.session, pt)


def save_draft(ctx, key, body):
    """Replace the draft's content (or start a draft with it). The content is checked first: 422 with every problem and its path."""
    pt = _lock_type(ctx.session, key)
    problems = _check_content(ctx, body.content)
    if problems:
        raise invalid(problems)
    sha = configcontent.sha256(body.content)
    draft = ctx.session.scalar(select(ConfigVersion).where(ConfigVersion.permit_type_id == pt.id, ConfigVersion.state == "draft").with_for_update())
    current = ctx.session.get(ConfigVersion, pt.current_version_id) if pt.current_version_id else None
    _check_revision(body.expected, draft or current)
    created = draft is None
    try:
        if created:
            draft = _new_draft(ctx, pt, body.content)
        else:
            draft.content, draft.content_sha256, draft.updated_at = body.content, sha, now()
        _log(ctx, "config.draft_saved", ("config_version", draft.id),
             {"key": pt.key, "version": draft.number, "sha": sha[:12], "slots": len(body.content["slots"]), **({"started": True} if created else {})})
        ctx.session.commit()
    except IntegrityError:
        ctx.session.rollback()
        raise HTTPException(409, "Someone else just started a draft of this permit type. Reload the page.")
    return detail(ctx.session, pt)


def discard_draft(ctx, key, expected=None):
    pt = _lock_type(ctx.session, key)
    draft = ctx.session.scalar(select(ConfigVersion).where(ConfigVersion.permit_type_id == pt.id, ConfigVersion.state == "draft").with_for_update())
    if draft is None:
        raise HTTPException(404, "There is no draft to discard.")
    _check_revision(expected, draft)
    ctx.session.delete(draft)
    _log(ctx, "config.draft_discarded", ("permit_type", pt.id), {"key": pt.key, "version": draft.number})
    ctx.session.commit()


def publish(ctx, key, expected=None):
    """The draft becomes the next version and the permit type's current one. 409 when there is no draft or it equals the current version."""
    pt = _lock_type(ctx.session, key)
    draft = ctx.session.scalar(select(ConfigVersion).where(ConfigVersion.permit_type_id == pt.id, ConfigVersion.state == "draft"))
    if draft is None:
        raise HTTPException(409, "There is no draft to publish.")
    _check_revision(expected, draft)
    current = ctx.session.get(ConfigVersion, pt.current_version_id) if pt.current_version_id else None
    if current is not None and current.content_sha256 == draft.content_sha256:
        raise HTTPException(409, f"No changes: the draft is the same as version {current.number}.")
    problems = _check_content(ctx, draft.content)
    if problems:
        raise invalid(problems)
    draft.state, draft.published_at, draft.published_by = "published", now(), ctx.who.user.id
    pt.current_version_id = draft.id
    _log(ctx, "config.published", ("config_version", draft.id),
         {"key": pt.key, "version": draft.number, "sha": draft.content_sha256[:12], "slots": len(draft.content["slots"])})
    ctx.session.commit()
    return detail(ctx.session, pt)


def preview_workflow(ctx, key, body):
    from . import workflow, workflow_editor

    permit = _type(ctx.session, key)
    choice = body.workflow or {}
    queues = workflow_editor.queues_for(ctx.session)
    fields = ()
    if "graph" in choice:
        version = ctx.session.scalar(select(ConfigVersion).where(ConfigVersion.permit_type_id == permit.id, ConfigVersion.state == "draft"))
        if version is None and permit.current_version_id:
            version = ctx.session.get(ConfigVersion, permit.current_version_id)
        if version is not None:
            fields = version.content["form"]["schema"].get("properties", {})
    problems = configcontent.workflow_problems(choice, queues=queues, fields=fields)
    if problems:
        raise invalid(problems)
    starter = choice.get("template") or workflow.DEFAULT_TEMPLATE
    graph = choice["graph"] if "graph" in choice else workflow.effective(starter, choice)[0]
    return {"graph": graph, "catalog": workflow_editor.catalog(), "queues": sorted(queues),
            "editable": starter in workflow.EDITABLE_TEMPLATES}


# ---------- applications pin a version ----------

def pin(session, permit_type):
    """(permit type, its current published version) when `permit_type` is the key of one of this county's permit types, else None (a
    free-text permit type, as before). Marks the version used (once). 409 when the permit type is inactive or has no published version."""
    key = (permit_type or "").strip()
    if not key:
        return None
    pt = session.scalar(select(PermitType).where(PermitType.key == key))
    if pt is None:
        return None
    if not pt.active:
        raise HTTPException(409, f"{pt.name} is not accepting applications.")
    version = session.get(ConfigVersion, pt.current_version_id) if pt.current_version_id else None
    if version is None:
        raise HTTPException(409, f"{pt.name} has no published configuration yet.")
    session.execute(update(ConfigVersion).where(ConfigVersion.id == version.id, ConfigVersion.used_at.is_(None)).values(used_at=now()))
    return pt, version


# ---------- routes ----------

def register(router, base, ctx_dep, **route_args):
    """Add the permit-type routes to `router` under `base` ("" for the county, "/platform/counties/{county_id}" for the platform
    root). `ctx_dep(action)` gives the dependency that returns a `Ctx` (and checks that the caller may do `action`)."""
    read, manage = ctx_dep("config.read"), ctx_dep("config.manage")
    path = base + "/permit-types"

    @router.get(base + "/config-templates", **route_args)
    def templates_route(ctx=Depends(manage)):
        """The starter templates (`config/templates/*.yaml`) a new permit type can be copied from."""
        return list_templates(ctx)

    @router.get(path, **route_args)
    def list_route(ctx=Depends(read)):
        """The county's permit types, each with its current version number and the draft, if any."""
        return list_types(ctx)

    @router.post(path, status_code=201, **route_args)
    def create_route(body: CreateIn, ctx=Depends(manage)):
        """A new permit type with a first draft, from a starter template (`template`) or blank (`key` and `name`)."""
        return create_type(ctx, body)

    @router.post(path + "/import", status_code=201, **route_args)
    async def import_route(request: Request, ctx=Depends(manage)):
        """Body: a YAML document (an export). A new permit type with a draft, or a new draft on the permit type with that key."""
        try:
            text = (await request.body()).decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(422, "The file must be UTF-8 text.")
        return await run_in_threadpool(import_type, ctx, text)

    @router.get(path + "/{key}", **route_args)
    def get_route(key: str, ctx=Depends(read)):
        """A permit type with its current version, its draft and the list of published versions."""
        return get_type(ctx, key)

    @router.patch(path + "/{key}", **route_args)
    def patch_route(key: str, body: PatchIn, ctx=Depends(manage)):
        """Rename a permit type or switch it off (`active` false: no new applications)."""
        return patch_type(ctx, key, body)

    @router.put(path + "/{key}/draft", **route_args)
    def save_route(key: str, body: DraftIn, ctx=Depends(manage)):
        """Replace the draft's content (starting a draft when there is none). 422 lists every problem with its path."""
        return save_draft(ctx, key, body)

    @router.delete(path + "/{key}/draft", status_code=204, **route_args)
    def discard_route(key: str, expected: str | None = None, ctx=Depends(manage)):
        discard_draft(ctx, key, expected)

    @router.post(path + "/{key}/publish", **route_args)
    def publish_route(key: str, expected: str | None = None, ctx=Depends(manage)):
        """The draft becomes the next version. 409 when there is no draft or nothing changed since the current version."""
        return publish(ctx, key, expected)

    @router.post(path + "/{key}/workflow-preview", **route_args)
    def workflow_preview_route(key: str, body: WorkflowPreviewIn, ctx=Depends(read)):
        """Resolve the editor's working copy without changing or running the workflow."""
        return preview_workflow(ctx, key, body)

    @router.get(path + "/{key}/versions/{number}", **route_args)
    def version_route(key: str, number: int, ctx=Depends(read)):
        return read_version(ctx, key, number)

    @router.post(path + "/{key}/validate-answers", **route_args)
    def validate_route(key: str, body: AnswersIn, ctx=Depends(read)):
        """Check answers against the form: `form` if given (a preview of unsaved edits), else the draft, else the current version. Changes nothing."""
        return validate_answers(ctx, key, None, body)

    @router.post(path + "/{key}/versions/{number}/validate-answers", **route_args)
    def validate_version_route(key: str, number: int, body: AnswersIn, ctx=Depends(read)):
        """The same, against published version `number`."""
        return validate_answers(ctx, key, number, body)

    @router.get(path + "/{key}/versions/{number}/export", **route_args)
    def export_route(key: str, number: int, ctx=Depends(read)):
        """The published version as a YAML document (importable into any county)."""
        return export_version(ctx, key, number)


def county_ctx(need, get_session):
    """`ctx_dep` for the county routes: `need(action)` (role check) and the request's county session."""
    def ctx_dep(action):
        def dep(who=Depends(need(action)), session=Depends(get_session)):
            return Ctx(session, who)
        return dep
    return ctx_dep


def platform_ctx(root_dep):
    """`ctx_dep` for the platform root's routes. `root_dep` is `platform_root.need_root()` (also put on each route, so the route list
    shows it). The county must exist (404). The county is set for the request (row-level security) and every write is logged as
    the platform's."""
    async def county_access(county_id: str, root=Depends(root_dep)):
        await run_in_threadpool(_county_or_404, county_id)
        current_jurisdiction.set(county_id)
        return root

    def platform_session(_=Depends(county_access)):
        with Session() as session:
            yield session

    def ctx_dep(action):
        def dep(county_id: str, request: Request, root=Depends(county_access), session=Depends(platform_session)):
            return Ctx(session, authz.Access(user=root, jurisdiction_id=county_id, role="platform"), root, auth.client_ip(request))
        return dep
    return ctx_dep


def _county_or_404(county_id):
    with Session() as session:
        if session.get(Jurisdiction, county_id) is None:
            raise HTTPException(404, "County not found")
