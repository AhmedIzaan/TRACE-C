"""T2.3 checks: document slots and conditions (backend/app/slots.py; Context.slots(); the completeness agent; upload and intake).
No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" api python /code/validation/test36_slots.py

Runs inside the api container (the app through TestClient; the database owner `fyp` for set-up and clean-up). Creates one throwaway
county (admin, reviewer, a stranger) and removes everything at the end. Read only on the demo county's real applications.
1. The rules, with no database: required-ness for each operator, the condition in plain words, hidden fields count as unanswered, no
   slot list is left in code.
2. The default (applications that pin nothing): the starter template's slots, from the file; the form columns are the answers.
3. A permit type with a "soils addendum" slot whose condition reads two fields is published; applications pinned to it with
   new_foundations true / false: GET /projects/{id}/slots (required, reason), intake, Context.slots(), and the completeness agent's
   `complete.slot_empty` findings (evidence names the form fields); a field the form hides counts as unanswered.
4. Uploads: only that application's slot keys (422 lists them); a slot that takes one file refuses a second (409); a blocked file does
   not fill a slot; an application keeps its version's slots after a newer version is published (F8).
5. Answers on applications (`projects.answers`): checked against the pinned form; refused without a permit type.
6. `/slots` is gone; roles (a reviewer reads, a stranger gets 404).
"""
import json
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import create_engine, select, text  # noqa: E402

import authkit  # noqa: E402
from app import config, configcontent, jsonlogic, slots  # noqa: E402
from app.context import Context  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.models import Project, Version  # noqa: E402
from pipeline.agents import fingerprint  # noqa: E402
from pipeline.agents.completeness import CompletenessAgent  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


var = lambda n: {"var": n}
eq = lambda n, v: {"==": [var(n), v]}


# ---------- 1. the rules ----------

def rules():
    print("the rules")
    content = {
        "form": {"schema": {"type": "object", "properties": {
            "foundations": {"type": "boolean", "title": "New foundations"},
            "kind": {"type": "string", "title": "Kind", "enum": ["house", "shop", "mill"]},
            "storeys": {"type": "integer", "title": "Storeys"},
            "note": {"type": "string", "title": "Note"}}},
            "ui": {"fields": {"kind": {"labels": {"house": "A house"}}, "note": {"show_if": eq("foundations", True)}}}},
        "slots": [
            {"key": "always", "label": "Always", "kind": "drawings", "multiple": True, "required_if": True},
            {"key": "never", "label": "Never", "kind": "other", "multiple": True, "required_if": False},
            {"key": "found", "label": "Found", "kind": "report", "multiple": True, "required_if": eq("foundations", True)},
            {"key": "notfound", "label": "Not found", "kind": "report", "multiple": True, "required_if": {"!=": [var("foundations"), True]}},
            {"key": "house", "label": "House", "kind": "report", "multiple": True, "required_if": {"in": [var("kind"), ["house", "mill"]]}},
            {"key": "both", "label": "Both", "kind": "report", "multiple": True, "required_if": {"and": [eq("foundations", True), eq("kind", "house")]}},
            {"key": "either", "label": "Either", "kind": "report", "multiple": True, "required_if": {"or": [eq("kind", "shop"), {"and": [eq("foundations", True), var("storeys")]}]}},
            {"key": "bare", "label": "Bare", "kind": "other", "multiple": True, "required_if": {"!": var("foundations")}},
            {"key": "noted", "label": "Noted", "kind": "other", "multiple": True, "required_if": var("note")}]}
    by = lambda answers: {s["key"]: s for s in slots.resolve(content, answers)}
    got = by({"foundations": True, "kind": "house", "storeys": 3})
    need = lambda g: sorted(k for k, s in g.items() if s["required"])
    check(need(got) == ["always", "both", "either", "found", "house"], f"foundations + house + 3 storeys requires {need(got)}")
    check(need(by({"foundations": False, "kind": "shop"})) == ["always", "bare", "either", "notfound"], "no foundations + shop")
    check(need(by({})) == ["always", "bare", "notfound"], "no answers: only what holds for nothing")
    check(got["always"]["reason"] == "Required for every submission" and got["always"]["condition"] == "every submission", "true: required for every submission")
    check(got["never"]["required"] is False and got["never"]["reason"] is None and got["never"]["condition"] is None, "false: never required, no condition")
    check(got["found"]["reason"] == "Required because New foundations is Yes" and got["found"]["condition"] == "New foundations is Yes", "== on a yes/no field in words")
    check(by({"foundations": False})["notfound"]["reason"] == "Required because New foundations is not Yes", "!= in words")
    check(got["house"]["condition"] == "Kind is one of A house, mill", "in: a list of choices, with the form's labels")
    check(got["both"]["reason"] == "Required because New foundations is Yes and Kind is A house", "and")
    check(got["either"]["condition"] == "Kind is shop or (New foundations is Yes and Storeys is answered)", "or with a nested and in brackets")
    check(got["bare"]["condition"] == "New foundations is No" and got["noted"]["condition"] == "Note is answered", "! and a bare field")
    check([f["name"] for f in got["either"]["fields"]] == ["foundations", "kind", "storeys"], "fields are listed in form order")
    check([(f["label"], f["shown"]) for f in got["both"]["fields"]] == [("New foundations", "Yes"), ("Kind", "A house")], "fields carry the answer as a person reads it")
    check(by({})["found"]["fields"] == [{"name": "foundations", "label": "New foundations", "answer": None, "shown": "no answer"}], "an unanswered field says so")
    visible = slots.formschema.resolve(content["form"], {"foundations": False, "note": "important"})[0]
    check("note" not in visible and not by(visible)["noted"]["required"], "a field the form hides (show_if false) counts as unanswered")
    visible = slots.formschema.resolve(content["form"], {"foundations": True, "note": "important"})[0]
    check(by(visible)["noted"]["required"], "...and counts once the form shows it")
    check(all(s["if_missing"] == "blocked" for s in got.values()), "if_missing is blocked when the slot does not say")
    # one evaluator
    import app.slots as module
    check(module.jsonlogic is jsonlogic, "slots use backend/app/jsonlogic.py, the one evaluator")
    # no slot list in code
    text_of = lambda p: (REPO / p).read_text(encoding="utf-8")
    check("SLOTS" not in text_of("pipeline/intake.py") and "required_slots" not in text_of("pipeline/intake.py"), "pipeline/intake.py holds no slot list")
    agent_src = text_of("pipeline/agents/completeness.py")
    check(not any(k in agent_src for k in ("geotech_report", "structural_calcs", "correction_response", "intake.SLOTS")), "the completeness agent names no slot")
    main_src = text_of("backend/app/main.py")
    check("intake.SLOTS" not in main_src and not any(k in main_src for k in ("geotech_report", "structural_calcs")), "main.py names no slot")


# ---------- the world ----------

class World:
    pass


def build(suffix):
    w = World()
    w.slug, w.id = f"slt-{suffix}", str(uuid.uuid4())
    with owner.begin() as c:
        c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"),
                  {"i": w.id, "n": f"Slots {w.slug}", "s": w.slug})
    mk = authkit.new_user
    w.u = {r: mk(owner, r, name=f"Name {r}") for r in ("admin", "reviewer", "stranger")}
    authkit.add_membership(owner, w.u["admin"], w.id, "county_admin")
    authkit.add_membership(owner, w.u["reviewer"], w.id, "reviewer")
    w.admin = w.u["admin"].client(w.slug)
    w.reviewer = w.u["reviewer"].client(w.slug)
    w.stranger = w.u["stranger"].client(w.slug)
    return w


def cleanup(w):
    authkit.remove_users(owner)
    if w is None:
        return
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_config', 'on', true)"))
        authkit.purge_activity(c, "jurisdiction_id = :j", j=w.id)
        for t in ("support_grants", "invitations", "memberships"):
            c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": w.id})
        c.execute(text("update projects set permit_type_id = null, config_version_id = null where jurisdiction_id = :j"), {"j": w.id})
        c.execute(text("update permit_types set current_version_id = null where jurisdiction_id = :j"), {"j": w.id})
        c.execute(text("delete from findings where jurisdiction_id = :j"), {"j": w.id})
        for t in ("jobs", "files", "versions", "projects", "config_versions", "permit_types", "record_counters"):
            c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": w.id})
        c.execute(text("delete from jurisdictions where id = :j"), {"j": w.id})


SOILS = {"key": "soils_addendum", "label": "Soils addendum", "kind": "report", "multiple": False, "if_missing": "warning",
         "help": "Needed for mat foundations.",
         "required_if": {"and": [eq("new_foundations", True), eq("foundation_type", "mat_slab")]}}


def keys(rows):
    return [s["key"] for s in rows]


def required(rows):
    return sorted(s["key"] for s in rows if s["required"])


def agent_findings(county_id, project_id):
    with use_jurisdiction(county_id), Session() as s:
        version = s.scalars(select(Version).where(Version.project_id == project_id).order_by(Version.number.desc())).first()
        ctx = Context(s, version.id)
        return ctx.slots(), CompletenessAgent().run(ctx, {})


def add_file(w, project_id, slot, status="ok", name="x.pdf", sha="a"):
    """A stored file row in the project's newest version, as the owner (no real upload, no worker)."""
    with owner.begin() as c:
        version = c.execute(text("select id from versions where project_id = :p order by number desc limit 1"), {"p": project_id}).scalar()
        fid = str(uuid.uuid4())
        c.execute(text("insert into files (id, jurisdiction_id, project_id, version_id, slot, name, sha256, size, status, checks, info, uploaded_at) "
                       "values (:i, :j, :p, :v, :s, :n, :h, 1, :st, '[]', '{}', now())"),
                  {"i": fid, "j": w.id, "p": project_id, "v": version, "s": slot, "n": name, "h": (sha * 64)[:64], "st": status})
    return fid


# ---------- 2. the default ----------

def default(w):
    print("the default (no pinned version)")
    template = configcontent.templates()[config.DEFAULT_TEMPLATE]["content"]
    p = w.admin.post("/projects", json={"name": "slt-plain", "jurisdiction": "x", "permit_type": "free text", "new_foundations": True, "structural_work": False}).json()
    got = w.admin.get(f"/projects/{p['id']}/slots")
    check(got.status_code == 200 and keys(got.json()) == [s["key"] for s in template["slots"]], "an application with no pin gets the starter template's slots, in its order")
    check(p["config_version_id"] is None and p["answers"] is None, "it pins nothing and has no stored answers")
    rows = got.json()
    check(required(rows) == ["drawings", "geotech_report"], f"the form columns are its answers: new foundations yes, no structural work -> {required(rows)}")
    geo = next(s for s in rows if s["key"] == "geotech_report")
    check(geo["reason"] == "Required because New foundations is Yes" and geo["kind"] == "report" and geo["if_missing"] == "blocked" and geo["help"], "reason, kind, if_missing and help come from the template")
    check(next(s for s in rows if s["key"] == "structural_calcs")["if_missing"] == "warning", "structural calculations: a warning when missing")
    w.admin.patch(f"/projects/{p['id']}", json={"new_foundations": False, "structural_work": True, "submission_type": "resubmittal"})
    rows = w.admin.get(f"/projects/{p['id']}/slots").json()
    check(required(rows) == ["correction_response", "drawings", "structural_calcs"], f"after changing the form columns -> {required(rows)}")
    check(next(s for s in rows if s["key"] == "correction_response")["reason"] == "Required because Submission type is Resubmittal after corrections", "a choice is shown by its label")
    intake = w.admin.get(f"/projects/{p['id']}/intake").json()
    check({c["code"]: c["level"] for c in intake["project_checks"]} == {"missing_drawings": "blocked", "missing_structural_calcs": "warning", "missing_correction_response": "warning"}, "intake: missing required slots are blocked or warnings as the slots say")
    check(intake["status"] == "blocked" and not intake["can_extract"], "intake is blocked while the drawings are missing")
    check(w.admin.get("/slots").status_code in (404, 405), "GET /slots is gone")
    w.plain = p["id"]
    # the demo county's real applications (read only): same rules over their columns
    demo = authkit.admin_client("demo")
    for project in demo.get("/projects").json():
        if project["config_version_id"] is not None:
            continue                # an application with a pinned form (such as the seeded demo applications, validation/seed_demo.py) follows its form, not the columns
        rows = demo.get(f"/projects/{project['id']}/slots").json()
        expect = {"drawings"} | ({"geotech_report"} if project["new_foundations"] else set()) | ({"structural_calcs"} if project["structural_work"] else set()) \
            | ({"correction_response"} if project["submission_type"] == "resubmittal" else set())
        check(set(required(rows)) == expect and project["config_version_id"] is None, f"demo application {project['name'][:24]!r}: required slots follow its form columns")


# ---------- 3. a published permit type ----------

def published_type(w):
    print("a permit type with a two-field condition")
    admin = w.admin
    made = admin.post("/permit-types", json={"template": "commercial_building", "key": "slt_commercial", "name": "Slots test"})
    check(made.status_code == 201, "permit type from the commercial template")
    content = json.loads(json.dumps(made.json()["draft"]["content"]))
    content["slots"].append(SOILS)
    check(admin.put("/permit-types/slt_commercial/draft", json={"content": content}).status_code == 200, "draft with the extra slot saved")
    bad = json.loads(json.dumps(content))
    bad["slots"][-1]["if_missing"] = "maybe"
    check(admin.put("/permit-types/slt_commercial/draft", json={"content": bad}).status_code == 422, "an if_missing other than blocked/warning is refused")
    bad["slots"][-1]["if_missing"] = "warning"
    bad["slots"][-1]["help"] = "x" * 501
    check(admin.put("/permit-types/slt_commercial/draft", json={"content": bad}).status_code == 422, "a help text over 500 characters is refused")
    check(admin.post("/permit-types/slt_commercial/publish").status_code == 200, "published v1")
    w.v1_content = content
    return content


def pinned(w):
    print("pinned applications: the geotech report is required if there are new foundations")
    admin = w.admin
    base = {"name": "slt", "address": "1 Main St", "scope": "slt scope", "structural_work": False, "submission_type": "initial"}
    mat = {**base, "new_foundations": True, "foundation_type": "mat_slab"}
    spread = {**base, "new_foundations": True, "foundation_type": "spread_footings"}
    none = {**base, "new_foundations": False, "foundation_type": "mat_slab"}       # the type is hidden when there are no new foundations
    made = {}
    for name, answers in (("mat", mat), ("spread", spread), ("none", none)):
        r = admin.post("/projects", json={"name": f"slt-{name}", "jurisdiction": "x", "permit_type": "slt_commercial", "answers": answers})
        check(r.status_code == 201 and r.json()["config_version_id"] and r.json()["answers"] == answers, f"application '{name}' created, pinned, answers stored")
        made[name] = r.json()["id"]
    w.made = made
    rows = {n: admin.get(f"/projects/{p}/slots").json() for n, p in made.items()}
    template_keys = [s["key"] for s in configcontent.templates()[config.DEFAULT_TEMPLATE]["content"]["slots"]]
    check(all(keys(r) == template_keys + ["soils_addendum"] for r in rows.values()), "the slots are the pinned version's, in order")
    check(required(rows["mat"]) == ["drawings", "geotech_report", "soils_addendum"], f"new foundations + mat slab -> {required(rows['mat'])}")
    check(required(rows["spread"]) == ["drawings", "geotech_report"], f"new foundations + spread footings -> {required(rows['spread'])}")
    check(required(rows["none"]) == ["drawings"], f"no new foundations (the hidden foundation type does not count) -> {required(rows['none'])}")
    soils = next(s for s in rows["mat"] if s["key"] == "soils_addendum")
    check(soils["reason"] == "Required because New foundations is Yes and Foundation type is Mat or slab", f"two-field reason in words: {soils['reason']!r}")
    check(next(s for s in rows["none"] if s["key"] == "soils_addendum")["condition"] == "New foundations is Yes and Foundation type is Mat or slab"
          and next(s for s in rows["none"] if s["key"] == "soils_addendum")["reason"] is None, "a slot that is not required still states its condition")

    # intake: levels follow if_missing
    intake = admin.get(f"/projects/{made['mat']}/intake").json()
    check({c["code"]: c["level"] for c in intake["project_checks"]} == {"missing_drawings": "blocked", "missing_geotech_report": "blocked", "missing_soils_addendum": "warning"}, "intake checks: blocked, blocked, warning")

    # Context.slots() is the same list; the completeness agent reads it
    ctx_slots, found = agent_findings(w.id, made["mat"])
    check(ctx_slots == rows["mat"], "Context.slots() equals GET /projects/{id}/slots")
    got = [(f.kind, f.severity, f.keys) for f in found]
    check(got == [("complete.slot_empty", "issue", ["drawings"]), ("complete.slot_empty", "issue", ["geotech_report"]), ("complete.slot_empty", "possible", ["soils_addendum"])], f"mat slab: {got}")
    geo = found[1]
    check(geo.sentence == "Required document missing: Geotechnical report or addendum (required because New foundations is Yes).", geo.sentence)
    check(geo.evidence == [{"document_id": None, "page_id": None, "box": None, "quote": "New foundations: Yes", "source": "form", "role": "application"}], "evidence is the form answer that requires it")
    check(found[2].evidence[0]["quote"] == "New foundations: Yes; Foundation type: Mat or slab" and found[2].info["fields"] == ["new_foundations", "foundation_type"], "evidence names each field the condition reads")
    check(found[1].fingerprint == fingerprint("complete.slot_empty", ["geotech_report"]), "the fingerprint is still kind + slot key")
    _, found = agent_findings(w.id, made["spread"])
    check([f.keys[0] for f in found] == ["drawings", "geotech_report"], "spread footings: no soils addendum finding")
    _, found = agent_findings(w.id, made["none"])
    check([f.keys[0] for f in found] == ["drawings"], "no new foundations: the geotech report is not asked for")

    # files fill slots; a blocked file does not
    add_file(w, made["mat"], "drawings", sha="b")
    add_file(w, made["mat"], "geotech_report", status="blocked", name="bad.txt", sha="c")
    _, found = agent_findings(w.id, made["mat"])
    check([f.keys[0] for f in found] == ["geotech_report", "soils_addendum"], "a drawing set fills its slot; a blocked file does not fill the report slot")
    geo_file = add_file(w, made["mat"], "geotech_report", sha="d", name="geo.pdf")
    soils_file = add_file(w, made["mat"], "soils_addendum", sha="e", name="soils.pdf")
    _, found = agent_findings(w.id, made["mat"])
    check(found == [], "with every required slot filled there is no finding")
    # the wrong-kind check reads the slot's kind: a drawing set in a `report` slot
    with owner.begin() as c:
        c.execute(text("insert into documents (id, jurisdiction_id, project_id, version_id, file_id, kind, first_page, last_page, info, flags) "
                       "select :i, :j, project_id, version_id, id, 'drawing_set', 1, 5, '{}', '[]' from files where id = :f"),
                  {"i": str(uuid.uuid4()), "j": w.id, "f": geo_file})
    _, found = agent_findings(w.id, made["mat"])
    check([(f.kind, f.keys) for f in found] == [("complete.wrong_type", ["geotech_report", "geo.pdf"])]
          and found[0].sentence == '"geo.pdf" is in the Geotechnical report or addendum slot but 5 of its 5 pages are drawing size (11x17 or larger). Is this the right slot?',
          "a drawing set in a slot of kind `report` is flagged (kind comes from the slot)")
    with owner.begin() as c:
        c.execute(text("update documents set kind = 'report' where file_id = :f"), {"f": geo_file})
        c.execute(text("insert into documents (id, jurisdiction_id, project_id, version_id, file_id, kind, first_page, last_page, info, flags) "
                       "select :i, :j, project_id, version_id, id, 'report', 1, 5, '{}', '[]' from files where id = :f"),
                  {"i": str(uuid.uuid4()), "j": w.id, "f": soils_file})
    _, found = agent_findings(w.id, made["mat"])
    check(found == [], "reports in report slots: nothing to flag")
    return rows


# ---------- 4. uploads ----------

def uploads(w):
    print("uploads")
    admin, made = w.admin, w.made
    txt = {"file": ("x.txt", b"not a pdf", "text/plain")}
    r = admin.post(f"/projects/{made['spread']}/files", data={"slot": "nope"}, files=txt)
    check(r.status_code == 422 and all(k in r.json()["detail"] for k in ("drawings", "geotech_report", "soils_addendum", "other")), f"an unknown slot: 422 listing the valid keys ({r.json()['detail'][:70]}...)")
    r = admin.post(f"/projects/{made['spread']}/files", data={"slot": "drawings"}, files=txt)
    check(r.status_code == 201 and r.json()["slot"] == "drawings" and r.json()["status"] == "blocked", "a valid slot key: accepted (a non-PDF is stored as blocked)")
    r = admin.post(f"/projects/{w.plain}/files", data={"slot": "soils_addendum"}, files=txt)
    check(r.status_code == 422 and "soils_addendum" not in r.json()["detail"].split("use one of:")[1], "an application with no pin cannot use another permit type's slot")
    # a slot that takes one file
    r = admin.post(f"/projects/{made['spread']}/files", data={"slot": "soils_addendum"}, files=txt)
    check(r.status_code == 201, "soils addendum (one file): the first upload is accepted (blocked file)")
    r = admin.post(f"/projects/{made['spread']}/files", data={"slot": "soils_addendum"}, files=txt)
    check(r.status_code == 201, "a blocked file does not occupy the slot")
    add_file(w, made["spread"], "soils_addendum", sha="f", name="soils.pdf")
    r = admin.post(f"/projects/{made['spread']}/files", data={"slot": "soils_addendum"}, files=txt)
    check(r.status_code == 409 and "takes one file" in r.json()["detail"], f"a second file in a one-file slot: 409 ({r.json()['detail']})")
    r = admin.post(f"/projects/{made['spread']}/files", data={"slot": "drawings"}, files=txt)
    check(r.status_code == 201, "a slot that takes several files accepts more")

    # F8: a later version changes the slots, the application keeps its own
    draft = admin.put("/permit-types/slt_commercial/draft", json={"content": {**w.v1_content, "slots": [s for s in w.v1_content["slots"] if s["key"] != "soils_addendum"]}})
    check(draft.status_code == 200 and admin.post("/permit-types/slt_commercial/publish").status_code == 200, "version 2 without the soils addendum slot published")
    check(keys(admin.get(f"/projects/{made['mat']}/slots").json())[-1] == "soils_addendum", "an application pinned to version 1 keeps its slots")
    new = admin.post("/projects", json={"name": "slt-v2", "jurisdiction": "x", "permit_type": "slt_commercial", "answers": {"name": "n", "address": "a", "scope": "s", "new_foundations": False}}).json()
    check("soils_addendum" not in keys(admin.get(f"/projects/{new['id']}/slots").json()), "a new application pins version 2 and gets its slots")
    r = admin.post(f"/projects/{new['id']}/files", data={"slot": "soils_addendum"}, files=txt)
    check(r.status_code == 422, "version 2's application cannot upload into the removed slot")


# ---------- 5. answers, roles ----------

def answers_and_roles(w):
    print("answers and roles")
    admin = w.admin
    r = admin.post("/projects", json={"name": "slt-bad", "jurisdiction": "x", "permit_type": "slt_commercial", "answers": {"name": "n"}})
    check(r.status_code == 422 and any(e["path"] == "address" for e in r.json()["detail"]["errors"]), "answers that miss a required field of the form: 422 with its path")
    r = admin.post("/projects", json={"name": "slt-bad", "jurisdiction": "x", "permit_type": "slt_commercial", "answers": {"name": "n", "address": "a", "nope": 1}})
    check(r.status_code == 422, "an answer to a field the form does not have: 422")
    r = admin.post("/projects", json={"name": "slt-bad", "jurisdiction": "x", "answers": {"name": "n"}})
    check(r.status_code == 422 and "permit type" in json.dumps(r.json()), "answers without a permit type: 422")
    check(scalar("select count(*) from projects where jurisdiction_id = :j and name = 'slt-bad'", j=w.id) == 0, "nothing was created by the refused requests")
    p = w.made["none"]
    ok = admin.patch(f"/projects/{p}", json={"answers": {"name": "n", "address": "a", "scope": "s", "new_foundations": True, "foundation_type": "mat_slab"}})
    check(ok.status_code == 200 and required(admin.get(f"/projects/{p}/slots").json()) == ["drawings", "geotech_report", "soils_addendum"], "PATCH answers changes what is required")
    check(admin.patch(f"/projects/{p}", json={"answers": {"name": "n"}}).status_code == 422, "PATCH with answers that do not fit: 422")
    check(admin.get(f"/projects/{p}").json()["answers"]["new_foundations"] is True, "the refused PATCH changed nothing")
    check(w.reviewer.get(f"/projects/{p}/slots").status_code == 200, "a reviewer reads the slots")
    check(w.stranger.get(f"/projects/{p}/slots").status_code == 404, "a stranger gets 404")
    check(admin.get("/projects/nonexistent/slots").status_code == 404, "an unknown application: 404")


def main():
    rules()
    w = None
    try:
        w = build(uuid.uuid4().hex[:6])
        default(w)
        published_type(w)
        pinned(w)
        uploads(w)
        answers_and_roles(w)
    finally:
        cleanup(w)
    left = scalar("select count(*) from jurisdictions where slug like 'slt-%'") + scalar("select count(*) from users where email like '%@authkit.invalid'")
    check(left == 0, "cleanup: the test county, its permit types, applications and users are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
