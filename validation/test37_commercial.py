"""T2.4 checks: the commercial building starter template (config/templates/commercial_building.yaml). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" api python /code/validation/test37_commercial.py

Runs inside the api container (the app through TestClient; the database owner `fyp` for set-up and clean-up). Creates one throwaway
county and removes everything at the end. The demo county's Oaks application is only READ (its form columns, its drawing set's
title, its file rows); nothing of it is written into config or code.
1. The template: valid, a good set of questions (project, building, work included, design professionals, people, submission), every
   follow-up appears only when its question says so, every slot condition reads a question of the form, no sample-project value in it.
2. Slots: each condition asks for its document (and only then); the documents added by T2.4 are warnings, kind `other`.
3. "Oaks can be submitted through it": the permit type is made from the template and published; an application pinned to it gets
   answers built from Oaks' own form columns; the answers validate; Oaks' file rows (same sha256, same stored object) are copied into
   its slots; /slots shows each required slot with a file except the one document Oaks really lacks (structural calculations, a known
   gap: the unpinned Oaks has the same finding with the same fingerprint); intake lets it through as a warning; when the applicant
   says there are no structural calculations to give, every required slot is filled and the completeness agent has no slot_empty.
"""
import json
import re
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import create_engine, select, text  # noqa: E402

import authkit  # noqa: E402
from app import config, configcontent, formschema, slots, storage  # noqa: E402
from app.context import Context  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.models import Version  # noqa: E402
from pipeline.agents import fingerprint  # noqa: E402
from pipeline.agents.completeness import CompletenessAgent  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []
KEY = "commercial_building"


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def rows(sql, **params):
    with owner.connect() as c:
        return [dict(r) for r in c.execute(text(sql), params).mappings()]


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


def required(rows_):
    return sorted(s["key"] for s in rows_ if s["required"])


# ---------- 1. the template ----------

def template():
    print("the template")
    found = configcontent.templates()
    check(KEY in found and configcontent.check(found[KEY]["content"]) == [], "the commercial template is valid")
    content = found[KEY]["content"]
    schema, ui = content["form"]["schema"], content["form"]["ui"]
    props = schema["properties"]
    sections = {s["title"]: s["fields"] for s in ui["sections"]}
    check(list(sections) == ["Project", "Building", "Work included", "Design professionals", "People", "Submission"], f"sections: {list(sections)}")
    check(sorted(n for f in sections.values() for n in f) == sorted(props), "every question is in a section")
    check(len(props) >= 30, f"{len(props)} questions")
    # the questions an application with no pinned version answers through its columns keep their names
    check(set(slots.FORM_COLUMNS) - {"permit_numbers"} <= set(props) and "permit_numbers" in props, "every form column of an unpinned application is still a question")
    for name in ("new_foundations", "structural_work", "submission_type"):
        check(name in props, f"{name} is still a question")
    # the questions the brief asks for
    for name in ("name", "address", "parcel", "valuation", "occupancy", "construction_type", "stories", "building_area", "scope", "project_type",
                 "architect_name", "architect_license", "engineer_name", "engineer_license", "contractor_name", "contractor_license",
                 "owner_name", "risk_category", "code_edition", "special_inspections", "new_foundations", "structural_work"):
        check(name in props, f"asks {name}")
    check(schema["required"] == ["name", "address", "scope"], f"required questions: {schema['required']}")
    check(all(ui["fields"][f].get("help") for f in ("address", "scope", "special_inspections", "deep_excavation", "conditioned_space")), "the harder questions have help in plain words")
    # follow-ups
    follow = {n: h["show_if"] for n, h in ui["fields"].items() if "show_if" in h}
    check(set(follow) == {"change_of_use", "foundation_type", "excavation_depth", "special_inspection_agency", "fire_protection_systems", "grease_interceptor", "previous_submission_note"},
          f"follow-ups: {sorted(follow)}")
    base = {"name": "N", "address": "A", "scope": "S"}

    def shown(answers):
        return set(formschema.resolve(content["form"], {**base, **answers})[1])
    for child, parent, value in (("foundation_type", "new_foundations", True), ("excavation_depth", "deep_excavation", True), ("special_inspection_agency", "special_inspections", True),
                                 ("fire_protection_systems", "fire_protection_work", True), ("grease_interceptor", "food_service", True)):
        check(child in shown({parent: value}) and child not in shown({parent: False}) and child not in shown({}), f"{child} shows only when {parent} is Yes")
    check("change_of_use" in shown({"project_type": "alteration"}) and "change_of_use" in shown({"project_type": "tenant_improvement"})
          and "change_of_use" not in shown({"project_type": "new_building"}), "change of use is asked for alterations and fit-outs only")
    check(formschema.validate(content["form"], {**base, "excavation_depth": -3, "deep_excavation": True}) == [{"path": "excavation_depth", "message": "Must be at least 0."}], "a negative depth is refused")
    check(formschema.validate(content["form"], {**base, "excavation_depth": -3, "deep_excavation": False}) == [], "...and a hidden follow-up is dropped")
    errors = formschema.validate(content["form"], {**base, "construction_type": "IX", "stories": 0, "applicant_email": "nope"})
    check(sorted(e["path"] for e in errors) == ["applicant_email", "construction_type", "stories"], f"bad options, numbers and emails are refused: {[e['path'] for e in errors]}")
    check(formschema.validate(content["form"], {**base, "construction_type": "IIB", "stories": 3, "valuation": 1250000, "sprinklered": "full",
                                                "fire_protection_work": True, "fire_protection_systems": ["sprinkler", "alarm"], "applicant_email": "a@b.co"}) == [], "good answers pass")
    # no sample-project value in the template
    raw = (config.CONFIG_DIR / "templates" / f"{KEY}.yaml").read_text(encoding="utf-8").lower()
    values = set()
    for p in rows("select name, address, parcel, scope, jurisdiction from projects"):
        values |= {v for v in p.values() if isinstance(v, str)}
    values = {v for v in values if len(v) >= 6}
    bad = sorted(v for v in values if v.lower() in raw)
    check(not bad, f"no name, address, scope or authority of an existing application appears in the template ({len(values)} values compared)")


# ---------- 2. the slots ----------

def conditions():
    print("slot conditions")
    content = configcontent.templates()[KEY]["content"]
    form = content["form"]
    keys = [s["key"] for s in content["slots"]]
    check(keys == ["drawings", "geotech_report", "structural_calcs", "special_inspection_statement", "energy_compliance", "shoring_plans",
                   "fire_protection_plans", "truss_drawings", "correction_response", "other"], f"slots in order: {keys}")
    by = lambda answers: slots.resolve(content, formschema.resolve(form, answers)[0])
    check(required(by({})) == ["drawings"], "no answers: only the drawing set")
    each = {"new_foundations": "geotech_report", "structural_work": "structural_calcs", "special_inspections": "special_inspection_statement",
            "conditioned_space": "energy_compliance", "deep_excavation": "shoring_plans", "fire_protection_work": "fire_protection_plans",
            "prefab_trusses": "truss_drawings"}
    for field, slot in each.items():
        check(required(by({field: True})) == sorted(["drawings", slot]), f"{field} Yes asks for {slot} and nothing else")
        check(required(by({field: False})) == ["drawings"], f"{field} No asks for nothing")
    check(required(by({"submission_type": "resubmittal"})) == ["correction_response", "drawings"], "a resubmittal asks for the response to corrections")
    allyes = by({**{f: True for f in each}, "submission_type": "resubmittal"})
    check(len(required(allyes)) == len(keys) - 1, "every answer Yes: every slot but 'other' is required")
    check(next(s for s in allyes if s["key"] == "special_inspection_statement")["reason"] == "Required because Work that needs special inspections is Yes", "the reason is a plain sentence")
    check(next(s for s in allyes if s["key"] == "shoring_plans")["reason"] == "Required because Deep excavation is Yes", "...for each slot")
    check({s["key"]: s["if_missing"] for s in allyes} == {"drawings": "blocked", "geotech_report": "blocked", "structural_calcs": "warning", "special_inspection_statement": "warning",
                                                          "energy_compliance": "warning", "shoring_plans": "warning", "fire_protection_plans": "warning", "truss_drawings": "warning",
                                                          "correction_response": "warning", "other": "blocked"}, "only the drawing set and the geotechnical report block")
    check({s["key"] for s in content["slots"] if s["kind"] == "other"} == {"special_inspection_statement", "energy_compliance", "shoring_plans", "fire_protection_plans", "truss_drawings", "other"}
          and all(s["help"] for s in content["slots"]), "the new documents are kind `other` and each has help")
    # what an application with no pinned version sees (its form columns): unchanged
    cols = {"new_foundations": True, "structural_work": True, "submission_type": "initial", "cycle": 1, "name": "x", "address": "y", "occupancy": None}
    check(required(slots.resolve(content, formschema.resolve(form, cols)[0])) == ["drawings", "geotech_report", "structural_calcs"], "form columns only: the same three slots as before T2.4")


# ---------- 3. Oaks through it ----------

class World:
    pass


def build(suffix):
    w = World()
    w.slug, w.id = f"cb37-{suffix}", str(uuid.uuid4())
    with owner.begin() as c:
        c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"),
                  {"i": w.id, "n": f"Commercial {w.slug}", "s": w.slug})
    w.admin_user = authkit.new_user(owner, "admin", name="Name admin")
    authkit.add_membership(owner, w.admin_user, w.id, "county_admin")
    w.admin = w.admin_user.client(w.slug)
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


def agent_findings(county_id, project_id):
    with use_jurisdiction(county_id), Session() as s:
        version = s.scalars(select(Version).where(Version.project_id == project_id).order_by(Version.number.desc())).first()
        ctx = Context(s, version.id)
        return ctx.slots(), CompletenessAgent().run(ctx, {})


def read_oaks():
    """Oaks as the demo county holds it: its row, its newest version's file rows, the title of its drawing set. Read only."""
    found = rows("select p.* from projects p join jurisdictions j on j.id = p.jurisdiction_id where j.slug = 'demo' and p.name ilike 'oaks%' order by p.created_at")
    check(len(found) == 1, f"the demo county has one Oaks application ({len(found)})")
    oaks = found[0]
    version = rows("select * from versions where project_id = :p order by number desc limit 1", p=oaks["id"])[0]
    files = rows("select * from files where project_id = :p and version_id = :v order by slot, name", p=oaks["id"], v=version["id"])
    title = scalar("select d.title from documents d where d.project_id = :p and d.version_id = :v and d.kind = 'drawing_set' order by d.first_page limit 1", p=oaks["id"], v=version["id"])
    check(len(files) >= 2, f"Oaks has {len(files)} files in version {version['number']}: {sorted({f['slot'] for f in files})}")
    return oaks, files, title


def answers_from(oaks, props, drawing_title):
    """The answers Oaks' own data gives: every form column of the application that the form asks (nothing typed here)."""
    out = {}
    for name in slots.FORM_COLUMNS:
        value = oaks[name]
        if name not in props or value in (None, "", []):
            continue
        out[name] = ", ".join(value) if isinstance(value, list) else value
    if "scope" in props and "scope" not in out and drawing_title:      # Oaks has no scope text: the title of its drawing set describes the work
        out["scope"] = drawing_title
    return out


def oaks_through(w):
    print("Oaks through the template")
    oaks, oaks_files, title = read_oaks()
    admin = w.admin
    templates = {t["key"] for t in admin.get("/config-templates").json()}
    check(KEY in templates, "the template is offered to a county")
    made = admin.post("/permit-types", json={"template": KEY})
    check(made.status_code == 201 and made.json()["draft"]["number"] == 1, "a permit type made from the template")
    check(admin.post(f"/permit-types/{KEY}/publish").status_code == 200, "published as version 1")
    props = made.json()["draft"]["content"]["form"]["schema"]["properties"]
    answers = answers_from(oaks, props, title)
    check({"name", "address", "scope"} <= set(answers), f"Oaks' data answers the required questions; {len(answers)} answers: {sorted(answers)}")
    check(answers["name"] == oaks["name"] and answers["address"] == oaks["address"], "name and address are Oaks' own")
    v = admin.post(f"/permit-types/{KEY}/validate-answers", json={"answers": answers}).json()
    check(v["ok"] is True and v["errors"] == [] and v["source"] == {"state": "published", "number": 1}, f"the answers validate against version 1: {v}")
    r = admin.post("/projects", json={"name": oaks["name"], "jurisdiction": oaks["jurisdiction"], "permit_type": KEY, "answers": answers})
    check(r.status_code == 201 and r.json()["config_version_id"] and r.json()["answers"] == answers, "an application pinned to version 1 with those answers")
    pid = r.json()["id"]

    # the slots before any file: what Oaks must supply
    got = admin.get(f"/projects/{pid}/slots").json()
    check([s["key"] for s in got] == [s["key"] for s in configcontent.templates()[KEY]["content"]["slots"]], "GET /slots: the template's slots in order")
    need = required(got)
    check(need == ["drawings", "geotech_report", "structural_calcs"], f"Oaks' answers require {need}")
    check(next(s for s in got if s["key"] == "structural_calcs")["reason"] == "Required because Structural work is Yes", "structural calculations: required because structural work is Yes")
    # copy Oaks' file rows into the new application: same sha256, same stored object (nothing is uploaded)
    with owner.begin() as c:
        version = c.execute(text("select id from versions where project_id = :p order by number desc limit 1"), {"p": pid}).scalar()
        for f in oaks_files:
            check(f["object_key"] and storage.exists(f["object_key"]), f"stored object of {f['name']} exists ({f['object_key'][:14]}...)")
            c.execute(text("insert into files (id, jurisdiction_id, project_id, version_id, slot, note, name, object_key, sha256, size, pages, status, checks, info, uploaded_at) "
                           "values (:i, :j, :p, :v, :slot, :note, :name, :key, :sha, :size, :pages, :status, cast(:checks as jsonb), cast(:info as jsonb), now())"),
                      {"i": str(uuid.uuid4()), "j": w.id, "p": pid, "v": version, "slot": f["slot"], "note": f["note"], "name": f["name"], "key": f["object_key"],
                       "sha": f["sha256"], "size": f["size"], "pages": f["pages"], "status": f["status"], "checks": json.dumps(f["checks"]), "info": json.dumps(f["info"])})
    mine = rows("select slot, name, sha256, object_key, size, pages from files where project_id = :p order by slot, name", p=pid)
    theirs = [{k: f[k] for k in ("slot", "name", "sha256", "object_key", "size", "pages")} for f in oaks_files]
    check(mine == theirs, f"the copies carry Oaks' slots, names, sha256, stored objects and sizes ({len(mine)} files)")
    check(scalar("select count(distinct object_key) from files where object_key = any(:k)", k=[f["object_key"] for f in oaks_files]) == len({f["object_key"] for f in oaks_files}), "no new object: the copies point at the existing ones")

    # which required slots have a file?
    filled = {f["slot"] for f in mine}
    empty = [k for k in need if k not in filled]
    check(set(need) - set(empty) >= {"drawings", "geotech_report"}, f"drawings and the geotechnical reports fill their slots; empty required: {empty}")
    intake = admin.get(f"/projects/{pid}/intake").json()
    levels = {c["code"]: c["level"] for c in intake["project_checks"]}
    check(levels == {f"missing_{k}": "warning" for k in empty}, f"intake: only the missing required slots are flagged, as warnings: {levels}")
    check(intake["status"] != "blocked", f"intake does not block the submission (status {intake['status']})")
    ctx_slots, found = agent_findings(w.id, pid)
    check(ctx_slots == admin.get(f"/projects/{pid}/slots").json(), "Context.slots() equals GET /slots")
    check([(f.kind, f.keys) for f in found] == [("complete.slot_empty", k) for k in ([e] for e in empty)], f"completeness: slot_empty for {empty} and nothing else")
    # the same gap, found the same way, on the application that pins no version
    if empty == ["structural_calcs"]:
        demo_fp = rows("select fingerprint from findings where project_id = :p and kind = 'complete.slot_empty'", p=oaks["id"])
        check(found[0].fingerprint == fingerprint("complete.slot_empty", ["structural_calcs"]) and [r["fingerprint"] for r in demo_fp] == [found[0].fingerprint],
              "...with the fingerprint Oaks already has without a pinned version")

    # the applicant says there is nothing to calculate: every required slot is filled, no slot_empty
    r = admin.patch(f"/projects/{pid}", json={"answers": {**answers, "structural_work": False}})
    check(r.status_code == 200, "answers changed: no structural work")
    after = admin.get(f"/projects/{pid}/slots").json()
    check(all(s["key"] in filled for s in after if s["required"]), f"every required slot has a file: {required(after)}")
    ctx_slots, found = agent_findings(w.id, pid)
    check(found == [] and ctx_slots == after, "the completeness agent gives no slot_empty (no finding at all)")
    intake = admin.get(f"/projects/{pid}/intake").json()
    check(intake["project_checks"] == [] and intake["status"] != "blocked", f"intake: no missing-document check; the file warnings are Oaks' own (status {intake['status']}, can_extract {intake['can_extract']})")
    check(admin.patch(f"/projects/{pid}", json={"warnings_accepted": True}).status_code == 200
          and admin.get(f"/projects/{pid}/intake").json()["can_extract"] is True, "the person accepts the warnings: the application can go on to extraction (submitted)")
    # a fuller answer set asks for the new documents and the agent names each
    fuller = {**answers, "structural_work": False, "special_inspections": True, "special_inspection_agency": "A Test Inspection Co.", "conditioned_space": True}
    v = admin.post(f"/permit-types/{KEY}/validate-answers", json={"answers": fuller}).json()
    check(v["ok"] is True, "a fuller set of answers validates")
    check(admin.patch(f"/projects/{pid}", json={"answers": fuller}).status_code == 200, "...and is stored")
    ctx_slots, found = agent_findings(w.id, pid)
    check(sorted(f.keys[0] for f in found) == ["energy_compliance", "special_inspection_statement"], f"completeness asks for the statement of special inspections and the energy documents: {[f.keys[0] for f in found]}")
    check(all(f.severity == "possible" for f in found), "...as 'possible' (those slots are warnings)")
    # the unpinned Oaks was not touched
    check(rows("select permit_type, config_version_id, answers from projects where id = :p", p=oaks["id"])[0]
          == {"permit_type": oaks["permit_type"], "config_version_id": None, "answers": None}, "Oaks in the demo county is unchanged and still pins nothing")
    check(len(rows("select id from files where project_id = :p", p=oaks["id"])) >= len(oaks_files), "...with all its files")
    w.shared = [f["object_key"] for f in oaks_files]


def main():
    template()
    conditions()
    w = None
    try:
        w = build(uuid.uuid4().hex[:6])
        oaks_through(w)
    finally:
        cleanup(w)
    left = scalar("select count(*) from jurisdictions where slug like 'cb37-%'") + scalar("select count(*) from users where email like '%@authkit.invalid'")
    check(left == 0, "cleanup: the test county, its permit type, application and users are gone")
    check(all(storage.exists(k) for k in w.shared), "Oaks' stored objects are still there after the clean-up")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
