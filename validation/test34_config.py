"""T2.1 checks: permit types, config versions, drafts and publishing (backend/app/permit_config.py, configcontent.py,
jsonlogic.py, config/schemas, config/templates). No Gemini calls.

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test34_config.py

Runs inside the api container (the app through TestClient; the database owner `fyp` for set-up and clean-up). Creates three
throwaway counties (A and B with admins, C with no admin yet), users `*@authkit.invalid`, and removes everything at the end.
1. JSONLogic: evaluation, strict types, rejected shapes.
2. Content: the starter templates are valid; every kind of bad content is refused with a path; canonical hash; YAML limits.
3. Flow (county admin): template -> draft -> edit -> publish v1 -> edit -> publish v2; v1 never changes; identical publish is
   refused; invalid content is refused; blank permit type; duplicate key; discard; rename/deactivate.
4. The database: a published version cannot be changed or deleted (as the app role and as the owner), `used_at` is set once, one
   draft per permit type, row-level security, the app role cannot delete a permit type.
5. Export -> import round trip (into another county, and as a new draft of an existing key).
6. Applications pin the published version they started with; later versions do not move them; inactive / unpublished refuse.
7. Roles: reviewer/lead read only, outside reviewer/applicant refused, a stranger and another county get 404, a platform root under a
   grant reads only.
8. Platform root: may manage any county's configuration, with or without a county admin; not without the second factor; its writes
   are in the platform audit log and in the county's activity as `platform`; it still sees no application without a grant.
9. Activity: every write above wrote its event.
"""
import json
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import yaml  # noqa: E402
from sqlalchemy import create_engine, select, text  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402

import authkit  # noqa: E402
from app import config, configcontent, jsonlogic  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.models import ConfigVersion, PermitType  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


def refused(run, words):
    try:
        run()
    except DBAPIError as e:
        return any(w in str(e) for w in words)
    return False


# ---------- 1. JSONLogic ----------

def logic():
    print("JSONLogic")
    ev, var = jsonlogic.evaluate, lambda n: {"var": n}
    a = {"new_foundations": True, "kind": "house", "n": 1, "tags": ["x", "y"]}
    check(ev(True, a) is True and ev(False, a) is False, "true and false are rules")
    check(ev({"==": [var("new_foundations"), True]}, a) and not ev({"==": [var("new_foundations"), True]}, {"new_foundations": False}), "== on a field")
    check(ev({"!=": [var("kind"), "office"]}, a) and not ev({"!=": [var("kind"), "house"]}, a), "!=")
    check(ev({"and": [{"==": [var("kind"), "house"]}, var("new_foundations")]}, a) and not ev({"and": [var("kind"), var("missing")]}, a), "and")
    check(ev({"or": [var("missing"), var("kind")]}, a) and not ev({"or": [var("missing"), var("other")]}, a), "or")
    check(ev({"!": var("missing")}, a) and not ev({"!": var("kind")}, a) and ev({"!": [var("missing")]}, a), "!")
    check(ev({"in": [var("kind"), ["house", "office"]]}, a) and not ev({"in": [var("kind"), ["office"]]}, a) and ev({"in": ["ous", var("kind")]}, a), "in (a list of choices, or text inside text)")
    check(ev({"==": [var("missing"), None]}, a), "a field with no answer is null")
    check(not ev({"==": [var("n"), True]}, a) and not ev({"==": [var("n"), "1"]}, a) and ev({"==": [var("n"), 1.0]}, a), "no type conversion: 1 is not true, 1 is not \"1\"")
    check(not ev({"==": [var("tags"), "x"]}, a), "a list is not equal to a text")
    check(jsonlogic.var_names({"and": [{"==": [var("a"), 1]}, {"or": [var("b"), {"!": var("c")}]}]}) == {"a", "b", "c"}, "var_names finds every field read")
    ok = [True, False, {"==": [var("a"), "x"]}, {"in": [var("a"), ["x", "y"]]}, {"and": [var("a")]}]
    check(all(jsonlogic.check(r) == [] for r in ok), "valid rules pass check")
    bad = [None, 3, "x", [], {}, {"+": [1, 2]}, {"==": [1]}, {"==": [1, 2], "!=": [1, 2]}, {"var": 3}, {"var": "a.b"}, {"var": ""}, {"and": []},
           {"==": [[1], 2]}, {"in": [1, [{"a": 1}]]}]
    check(all(jsonlogic.check(r) for r in bad), f"all {len(bad)} bad shapes are refused with a message")
    deep = {"var": "a"}
    for _ in range(12):
        deep = {"!": deep}
    check(jsonlogic.check(deep), "a rule nested too deep is refused")


# ---------- 2. content ----------

def content():
    print("content")
    templates = configcontent.templates()
    check(set(templates) >= {"commercial_building", "house"}, f"starter templates found: {sorted(templates)}")
    check(all(configcontent.check(t["content"]) == [] for t in templates.values()), "every starter template is valid")
    cb = templates["commercial_building"]["content"]
    check([s["key"] for s in cb["slots"]] == ["drawings", "geotech_report", "structural_calcs", "special_inspection_statement", "energy_compliance", "shoring_plans",
                                                "fire_protection_plans", "truss_drawings", "correction_response", "other"], "the commercial template's slots, in order")
    rule = {s["key"]: s["required_if"] for s in cb["slots"]}
    wanted = {  # form -> the slots its conditions require (test36 checks the same through the slot rules)
        (): {"drawings"}, (("new_foundations", True),): {"drawings", "geotech_report"},
        (("structural_work", True), ("submission_type", "resubmittal")): {"drawings", "structural_calcs", "correction_response"},
        (("special_inspections", True), ("conditioned_space", True)): {"drawings", "special_inspection_statement", "energy_compliance"},
        (("deep_excavation", True), ("fire_protection_work", True), ("prefab_trusses", True)): {"drawings", "shoring_plans", "fire_protection_plans", "truss_drawings"},
        (("new_foundations", True), ("structural_work", True)): {"drawings", "geotech_report", "structural_calcs"}}
    for form, need in wanted.items():
        check({k for k in rule if jsonlogic.evaluate(rule[k], dict(form))} == need, f"template conditions require {sorted(need)} for {dict(form)}")
    check(configcontent.sha256(cb) == configcontent.sha256(json.loads(json.dumps(cb, sort_keys=True))), "the hash does not depend on key order")
    check(configcontent.canonical({"b": 1, "a": [1, 2]}) == '{"a":[1,2],"b":1}', "canonical JSON: sorted keys, no spaces")
    base = lambda: json.loads(json.dumps(cb))

    def problems_after(change):
        c = base()
        change(c)
        return configcontent.check(c)

    def has(problems, path_part, words):
        return any(path_part in p["path"] and words in p["message"].lower() for p in problems)

    cases = {
        "an unknown top-level field": (lambda c: c.update(extra=1), "", "additional"),
        "a missing part": (lambda c: c.pop("settings"), "", "settings"),
        "a bad slot key": (lambda c: c["slots"][0].update(key="Bad Key"), "slots/0/key", "does not match"),
        "a bad slot kind": (lambda c: c["slots"][1].update(kind="video"), "slots/1/kind", "video"),
        "a duplicate slot key": (lambda c: c["slots"][1].update(key="drawings"), "slots/1/key", "twice"),
        "a condition that reads an unknown field": (lambda c: c["slots"][1].update(required_if={"==": [{"var": "nope"}, True]}), "slots/1/required_if", "not a field"),
        "a condition with an unknown operator": (lambda c: c["slots"][1].update(required_if={"+": [1, 2]}), "slots/1/required_if", "unknown operator"),
        "a form schema that is not a JSON Schema": (lambda c: c["form"]["schema"]["properties"]["name"].update(type="nonsense"), "form/schema", "not a valid json schema"),
        "a remote $ref": (lambda c: c["form"]["schema"]["properties"].update(x={"$ref": "http://example.invalid/s.json"}), "form/schema", "local references"),
    }
    for what, (change, path, words) in cases.items():
        found = problems_after(change)
        check(has(found, path, words), f"refused with a path and message: {what} ({found[:1]})")
    check(configcontent.check("text") and configcontent.check({"form": 1}) and configcontent.check({"x": object()}), "not-an-object, wrong shapes and non-JSON values are refused")
    big = base()
    big["settings"] = {"x": "y" * 600_000}
    check(configcontent.check(big), "content over the size limit is refused")
    for text_, what in (("a: &x [1]\nb: *x\n", "anchors and aliases"), ("a: [", "broken YAML"), ("a: 2020-01-01\n", "a date"), ("a: !!python/object:os.system x\n", "a python tag")):
        try:
            configcontent.parse_yaml(text_)
            check(False, f"YAML with {what} is refused")
        except ValueError:
            check(True, f"YAML with {what} is refused")
    for text_, what in (("- 1\n", "a list"), ("key: house\nname: H\n", "no content"), ("key: House!\nname: H\ncontent: {}\n", "a bad key"),
                        ("key: house\nname: H\ncontent: {}\nzzz: 1\n", "an unknown field")):
        try:
            configcontent.document(text_)
            check(False, f"a document with {what} is refused")
        except ValueError:
            check(True, f"a document with {what} is refused")


# ---------- world ----------

class World:
    pass


def build(suffix):
    w = World()
    w.slug = {k: f"cfg-{k}-{suffix}" for k in "abc"}
    w.id = {k: str(uuid.uuid4()) for k in "abc"}
    with owner.begin() as c:
        for k in "abc":
            c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"),
                      {"i": w.id[k], "n": f"Config {w.slug[k]}", "s": w.slug[k]})
    mk = authkit.new_user
    w.u = {r: mk(owner, r.replace("_", ""), name=f"Name {r}") for r in ("county_admin", "review_lead", "reviewer", "outside_reviewer", "applicant", "b_admin", "stranger")}
    w.u["root"] = mk(owner, "root", name="Name root", root=True)
    for role in ("county_admin", "review_lead", "reviewer"):
        authkit.add_membership(owner, w.u[role], w.id["a"], role)
    authkit.add_membership(owner, w.u["b_admin"], w.id["b"], "county_admin")
    w.admin = w.u["county_admin"].client(w.slug["a"])
    w.badmin = w.u["b_admin"].client(w.slug["b"])
    w.pid = w.admin.post("/projects", json={"name": "cfg-existing", "jurisdiction": "x", "permit_type": "free text"}).json()["id"]
    authkit.add_membership(owner, w.u["outside_reviewer"], w.id["a"], "outside_reviewer", {"applications": [w.pid], "disciplines": ["structural"]})
    with owner.begin() as c:
        c.execute(text("update projects set owner_user_id = :u where id = :p"), {"u": w.u["applicant"].id, "p": w.pid})
    return w


def events(county, like="config.%", also="permit_type.%"):
    with owner.connect() as c:
        return c.execute(text("select event, actor_kind, actor_user_id, target_type, payload from activity where jurisdiction_id = :j and (event like :l or event like :a) order by created_at, id"),
                         {"j": county, "l": like, "a": also}).mappings().all()


def edit_label(content_, label):
    c = json.loads(json.dumps(content_))
    c["slots"][0]["label"] = label
    return c


# ---------- 3. flow ----------

def flow(w):
    print("flow: template -> draft -> publish v1 -> edit -> publish v2")
    admin = w.admin
    listed = admin.get("/config-templates")
    check(listed.status_code == 200 and {t["key"] for t in listed.json()} >= {"commercial_building", "house"}, "GET /config-templates lists the starter templates")
    check(admin.get("/permit-types").json() == [], "the county starts with no permit types")
    bad = admin.post("/permit-types", json={"template": "no_such"})
    check(bad.status_code == 422, "an unknown template: 422")
    made = admin.post("/permit-types", json={"template": "commercial_building"})
    check(made.status_code == 201, f"new permit type from a template ({made.status_code})")
    pt = made.json()
    w.key = pt["key"]
    check(pt["key"] == "commercial_building" and pt["name"] == "Commercial building" and pt["current"] is None and pt["draft"]["number"] == 1
          and pt["draft"]["state"] == "draft" and pt["versions"] == [], "it has a draft numbered 1 and no published version")
    original = pt["draft"]["content"]
    check(original == configcontent.templates()["commercial_building"]["content"], "the draft is a copy of the template")
    check(admin.post("/permit-types", json={"template": "commercial_building"}).status_code == 409, "the same key again: 409")
    check(admin.post("/permit-types", json={"template": "house", "key": "Not A Key"}).status_code == 422, "a bad key: 422")
    check(admin.get("/permit-types").json()[0]["draft"]["number"] == 1, "the list shows the draft")
    check(admin.post(f"/permit-types/{w.key}/publish").status_code == 200, "publish the first draft")
    after = admin.get(f"/permit-types/{w.key}").json()
    check(after["current"]["number"] == 1 and after["draft"] is None and [v["number"] for v in after["versions"]] == [1], "publishing the first draft makes version 1 current")
    v1_sha = after["current"]["content_sha256"]
    check(after["current"]["content"] == original and v1_sha == configcontent.sha256(original), "version 1 holds the template content, hash over canonical JSON")
    check(after["current"]["published_by"] == "Name county_admin", "published_by is the admin")
    check(admin.post(f"/permit-types/{w.key}/publish").status_code == 409, "publishing with no draft: 409")
    # a draft identical to the current version is refused
    same = admin.put(f"/permit-types/{w.key}/draft", json={"content": original})
    check(same.status_code == 200 and same.json()["draft"]["number"] == 2, "PUT draft starts draft number 2")
    refusal = admin.post(f"/permit-types/{w.key}/publish")
    check(refusal.status_code == 409 and "no changes" in refusal.json()["detail"].lower(), "publishing a draft identical to the current version: 409 no changes")
    check(admin.get(f"/permit-types/{w.key}").json()["draft"] is not None, "the draft is still there after the refusal")
    # invalid content
    broken = json.loads(json.dumps(original))
    broken["slots"][1]["required_if"] = {"==": [{"var": "ghost"}, True]}
    r = admin.put(f"/permit-types/{w.key}/draft", json={"content": broken})
    detail = r.json()["detail"]
    check(r.status_code == 422 and detail["errors"] and detail["errors"][0]["path"] == "slots/1/required_if" and "ghost" in detail["errors"][0]["message"],
          f"invalid content is refused with path and message ({detail['errors'][:1]})")
    check(admin.get(f"/permit-types/{w.key}").json()["draft"]["content"] == original, "a refused save leaves the draft as it was")
    # edit and publish v2
    edited = edit_label(original, "Drawing set (PDF)")
    r = admin.put(f"/permit-types/{w.key}/draft", json={"content": edited})
    check(r.status_code == 200 and r.json()["draft"]["content"]["slots"][0]["label"] == "Drawing set (PDF)", "edit the draft")
    check(r.json()["draft"]["content_sha256"] == configcontent.sha256(edited) and r.json()["draft"]["number"] == 2, "the hash follows the content; still draft 2")
    r = admin.post(f"/permit-types/{w.key}/publish")
    check(r.status_code == 200 and r.json()["current"]["number"] == 2 and r.json()["draft"] is None, "publish -> version 2 current")
    check([v["number"] for v in r.json()["versions"]] == [2, 1], "versions are listed newest first")
    v1 = admin.get(f"/permit-types/{w.key}/versions/1").json()
    v2 = admin.get(f"/permit-types/{w.key}/versions/2").json()
    check(v1["content"] == original and v1["content_sha256"] == v1_sha, "version 1 is unchanged by version 2")
    check(v2["content"] == edited and v2["content_sha256"] != v1_sha, "version 2 holds the edit")
    check(admin.get(f"/permit-types/{w.key}/versions/9").status_code == 404, "an unknown version: 404")
    w.v1, w.v2 = v1, v2
    # discard
    admin.put(f"/permit-types/{w.key}/draft", json={"content": edit_label(original, "Throwaway")})
    check(admin.delete(f"/permit-types/{w.key}/draft").status_code == 204 and admin.get(f"/permit-types/{w.key}").json()["draft"] is None, "discard removes the draft")
    check(admin.delete(f"/permit-types/{w.key}/draft").status_code == 404, "discarding again: 404")
    admin.put(f"/permit-types/{w.key}/draft", json={"content": edit_label(original, "Third")})
    check(admin.get(f"/permit-types/{w.key}").json()["draft"]["number"] == 3, "the next draft after a discard is numbered from the published versions (3)")
    admin.delete(f"/permit-types/{w.key}/draft")
    # blank, rename, deactivate
    blank = admin.post("/permit-types", json={"key": "blank_type", "name": "  Blank type "})
    check(blank.status_code == 201 and blank.json()["name"] == "Blank type" and blank.json()["draft"]["content"] == configcontent.blank(), "a blank permit type has a minimal draft")
    check(admin.post("/permit-types", json={"name": "No key"}).status_code == 422, "blank without a key: 422")
    check(admin.post("/permit-types", json={"key": "empty_name", "name": " "}).status_code == 422, "blank without a name: 422")
    check(admin.post("/permit-types/blank_type/publish").json()["current"]["number"] == 1, "a blank permit type can be published")
    check(admin.patch("/permit-types/blank_type", json={"name": "Blank renamed"}).json()["name"] == "Blank renamed", "rename")
    check(admin.patch("/permit-types/blank_type", json={}).status_code == 422, "patch with nothing: 422")
    check(admin.patch("/permit-types/blank_type", json={"active": False}).json()["active"] is False, "deactivate")
    check(admin.get("/permit-types/nope").status_code == 404, "an unknown permit type: 404")


# ---------- 4. database ----------

def database(w):
    print("the database")
    a = w.id["a"]
    ver = scalar("select v.id from config_versions v join permit_types t on t.id = v.permit_type_id where t.key = :k and v.number = 1 and v.jurisdiction_id = :j", k=w.key, j=a)

    def as_app(sql, **p):
        def run():
            with use_jurisdiction(a), Session() as s:
                s.execute(text(sql), {"i": ver, **p})
                s.commit()
        return run

    def as_owner(sql, **p):
        def run():
            with owner.begin() as c:
                c.execute(text(sql), {"i": ver, **p})
        return run

    for who, runner in (("the app role", as_app), ("the owner", as_owner)):
        for what, sql in (("content", "update config_versions set content = '{}'::jsonb where id = :i"),
                          ("hash", "update config_versions set content_sha256 = 'x' where id = :i"),
                          ("number", "update config_versions set number = 99 where id = :i"),
                          ("state", "update config_versions set state = 'draft' where id = :i"),
                          ("published_at", "update config_versions set published_at = now() where id = :i"),
                          ("delete", "delete from config_versions where id = :i")):
            check(refused(runner(sql), ["cannot be changed", "cannot be deleted"]), f"published version: changing {what} is refused for {who}")
    check(scalar("select content_sha256 from config_versions where id = :i", i=ver) == w.v1["content_sha256"], "version 1 is as it was")
    # used_at: once
    as_app("update config_versions set used_at = now() where id = :i and used_at is null")()
    stamp = scalar("select used_at from config_versions where id = :i", i=ver)
    check(stamp is not None, "used_at can be set on a published version")
    check(refused(as_app("update config_versions set used_at = now() + interval '1 day' where id = :i"), ["cannot be changed"]), "used_at cannot be changed once set")
    check(refused(as_app("update config_versions set used_at = null where id = :i"), ["cannot be changed"]), "used_at cannot be cleared")
    # one draft per permit type
    pt = scalar("select id from permit_types where key = :k and jurisdiction_id = :j", k=w.key, j=a)
    owner_row = lambda n: as_owner("insert into config_versions (id, jurisdiction_id, permit_type_id, number, state, content, content_sha256) values (gen_random_uuid()::text, :j, :p, :n, 'draft', '{}'::jsonb, 'x')", j=a, p=pt, n=n)
    owner_row(10)()
    check(refused(owner_row(11), ["ix_config_versions_one_draft", "duplicate key"]), "a second draft of one permit type is refused by the database")
    check(refused(owner_row(10), ["duplicate key"]), "a version number is unique per permit type")
    as_owner("delete from config_versions where permit_type_id = :p and number = 10", p=pt)()
    check(scalar("select count(*) from config_versions where permit_type_id = :p and state = 'draft'", p=pt) == 0, "a draft can be deleted")
    check(refused(as_app("delete from permit_types where id = :p", p=pt), ["permission denied"]), "the app role cannot delete a permit type")
    # row-level security
    with use_jurisdiction(w.id["b"]), Session() as s:
        check(s.scalars(select(PermitType)).all() == [] and s.scalars(select(ConfigVersion)).all() == [], "county B sees none of A's permit types or versions")
    with Session() as s:
        check(s.scalars(select(PermitType)).all() == [] and s.scalars(select(ConfigVersion)).all() == [], "with no county set nothing is visible")
    with use_jurisdiction(a), Session() as s:
        check(len(s.scalars(select(PermitType)).all()) >= 2, "county A sees its own")
    check(refused(as_app("insert into permit_types (id, jurisdiction_id, key, name) values ('x', :j, 'bad_row', 'x')", j=w.id["b"]), ["row-level security"]),
          "A cannot insert a permit type for B")
    check(refused(as_owner("insert into permit_types (id, jurisdiction_id, key, name) values (gen_random_uuid()::text, :j, 'Bad Key', 'x')", j=a), ["ck_permit_types_key"]), "the key pattern is a database constraint too")
    check(w.badmin.get(f"/permit-types/{w.key}").status_code == 404 and w.badmin.get("/permit-types").json() == [], "county B's admin: 404 for A's key, an empty list")
    check(w.badmin.get(f"/permit-types/{w.key}/versions/1/export").status_code == 404, "county B's admin cannot export A's version")


# ---------- 5. export / import ----------

def export_import(w):
    print("export and import")
    r = w.admin.get(f"/permit-types/{w.key}/versions/1/export")
    check(r.status_code == 200 and "yaml" in r.headers["content-type"] and "commercial_building-v1.yaml" in r.headers["content-disposition"], "export gives YAML")
    doc = yaml.safe_load(r.text)
    check(doc["key"] == w.key and doc["version"] == 1 and doc["content"] == w.v1["content"], "the YAML holds key, name, version and the exact content")
    back = w.badmin.post("/permit-types/import", content=r.text, headers={"Content-Type": "text/yaml"})
    check(back.status_code == 201 and back.json()["key"] == w.key and back.json()["draft"]["number"] == 1 and back.json()["current"] is None, "import into county B: a new permit type with a draft")
    check(back.json()["draft"]["content_sha256"] == w.v1["content_sha256"], "round trip: the imported draft has the same hash as the exported version")
    again = w.badmin.post("/permit-types/import", content=r.text)
    check(again.status_code == 409, "importing onto a permit type that has a draft: 409")
    pub = w.badmin.post(f"/permit-types/{w.key}/publish").json()
    check(pub["current"]["content_sha256"] == w.v1["content_sha256"], "published in B: same hash")
    new_draft = w.badmin.post("/permit-types/import", content=r.text)
    check(new_draft.status_code == 201 and new_draft.json()["draft"]["number"] == 2 and new_draft.json()["current"]["number"] == 1, "importing onto an existing key makes a new draft")
    check(w.badmin.post(f"/permit-types/{w.key}/publish").status_code == 409, "...and that draft equals the current version: no changes")
    w.badmin.delete(f"/permit-types/{w.key}/draft")
    for body, what in (("key: x\n", "a document without content"), ("a: [", "broken YAML"), ("key: house\nname: H\ncontent: {form: 1}\n", "invalid content")):
        check(w.badmin.post("/permit-types/import", content=body).status_code == 422, f"import of {what}: 422")
    check(w.badmin.post("/permit-types/import", content=b"\xff\xfe").status_code == 422, "import of non-UTF-8 bytes: 422")
    check(w.u["reviewer"].client(w.slug["a"]).post("/permit-types/import", content=r.text).status_code == 403, "a reviewer cannot import")


# ---------- 6. applications pin a version ----------

def pinning(w):
    print("applications pin a version")
    admin = w.admin
    with owner.connect() as c:
        pinned_before = c.execute(text("select count(*) from projects where permit_type_id is not null")).scalar()
    old = admin.get(f"/projects/{w.pid}").json()
    check(old["permit_type_id"] is None and old["config_version_id"] is None and old["permit_type"] == "free text", "an application made without a permit type key has no pin (free text kept)")
    created = admin.post("/projects", json={"name": "cfg-pinned", "jurisdiction": "x", "permit_type": w.key})
    check(created.status_code == 201, "POST /projects with a permit type key")
    p = created.json()
    v2_id = scalar("select id from config_versions where permit_type_id = (select id from permit_types where key = :k and jurisdiction_id = :j) and number = 2", k=w.key, j=w.id["a"])
    check(p["config_version_id"] == v2_id and p["permit_type_id"], "it pinned the current published version (2)")
    check(scalar("select used_at from config_versions where id = :i", i=v2_id) is not None, "that version is marked used")
    admin.put(f"/permit-types/{w.key}/draft", json={"content": edit_label(w.v2["content"], "Drawing set, final")})
    check(admin.post(f"/permit-types/{w.key}/publish").json()["current"]["number"] == 3, "version 3 published")
    check(admin.get(f"/projects/{p['id']}").json()["config_version_id"] == v2_id, "the application keeps version 2")
    later = admin.post("/projects", json={"name": "cfg-pinned-2", "jurisdiction": "x", "permit_type": w.key}).json()
    check(later["config_version_id"] != v2_id and scalar("select number from config_versions where id = :i", i=later["config_version_id"]) == 3, "a new application pins version 3")
    check(scalar("select content->'slots'->0->>'label' from config_versions where id = :i", i=v2_id) == "Drawing set (PDF)", "version 2 is unchanged")
    r = admin.post("/projects", json={"name": "cfg-inactive", "jurisdiction": "x", "permit_type": "blank_type"})
    check(r.status_code == 409 and "not accepting" in r.json()["detail"], "an inactive permit type: 409")
    admin.patch("/permit-types/blank_type", json={"active": True})
    admin.post("/permit-types", json={"key": "unpublished", "name": "Unpublished"})
    r = admin.post("/projects", json={"name": "cfg-unpub", "jurisdiction": "x", "permit_type": "unpublished"})
    check(r.status_code == 409 and "no published" in r.json()["detail"], "a permit type with no published version: 409")
    with owner.connect() as c:
        check(c.execute(text("select count(*) from projects where permit_type_id is not null")).scalar() - pinned_before == 2, "only the two new applications are pinned; every older one keeps null")
    check(w.badmin.post("/projects", json={"name": "x", "jurisdiction": "x", "permit_type": w.key}).json()["config_version_id"] is not None, "county B pins its own copy by the same key")


# ---------- 7. roles ----------

def roles(w):
    print("roles")
    body = {"content": w.v1["content"]}
    for role in ("review_lead", "reviewer"):
        c = w.u[role].client(w.slug["a"])
        check(c.get("/permit-types").status_code == 200 and c.get(f"/permit-types/{w.key}").status_code == 200 and c.get(f"/permit-types/{w.key}/versions/1/export").status_code == 200,
              f"{role}: reads permit types, versions and exports")
        writes = [c.post("/permit-types", json={"template": "house"}), c.put(f"/permit-types/{w.key}/draft", json=body), c.delete(f"/permit-types/{w.key}/draft"),
                  c.post(f"/permit-types/{w.key}/publish"), c.patch(f"/permit-types/{w.key}", json={"name": "x"}), c.get("/config-templates")]
        check([x.status_code for x in writes] == [403] * 6, f"{role}: every write (and the template list) is 403")
    for role in ("outside_reviewer", "applicant"):
        c = w.u[role].client(w.slug["a"])
        codes = [c.get("/permit-types").status_code, c.get(f"/permit-types/{w.key}").status_code, c.post("/permit-types", json={"template": "house"}).status_code]
        check(codes == [403, 403, 403], f"{role}: 403 on read and write ({codes})")
    stranger = w.u["stranger"].client(w.slug["a"])
    check(stranger.get("/permit-types").status_code == 404 and stranger.post("/permit-types", json={"template": "house"}).status_code == 404, "no membership: 404")
    from fastapi.testclient import TestClient
    from app.main import app
    check(TestClient(app, headers={"X-Jurisdiction": w.slug["a"]}).get("/permit-types").status_code == 401, "no session: 401")
    me = w.u["reviewer"].client(w.slug["a"]).get("/me/access").json()["actions"]
    check("config.read" in me and "config.manage" not in me, "/me/access: a reviewer has config.read and not config.manage")
    # a platform root: nothing without a grant, read only with one
    root = w.u["root"].client(w.slug["a"])
    check(root.get("/permit-types").status_code == 404, "a root without a grant: 404 (as a stranger)")
    with owner.begin() as c:
        c.execute(text("insert into support_grants (id, jurisdiction_id, grantee_user_id, granted_by, reason, ends_at) values (gen_random_uuid()::text, :j, :u, :a, 'config test', now() + interval '3 hours')"),
                  {"j": w.id["a"], "u": w.u["root"].id, "a": w.u["county_admin"].id})
    before = len(events(w.id["a"], "config.%", "permit_type.%"))
    check(root.get("/permit-types").status_code == 200 and root.get(f"/permit-types/{w.key}/versions/1").status_code == 200, "a root under a grant reads permit types and versions")
    writes = [root.post("/permit-types", json={"template": "house"}), root.put(f"/permit-types/{w.key}/draft", json=body), root.post(f"/permit-types/{w.key}/publish"),
              root.delete(f"/permit-types/{w.key}/draft"), root.get("/config-templates")]
    check([x.status_code for x in writes] == [403] * 5, "...and cannot write (403)")
    check(len(events(w.id["a"], "config.%", "permit_type.%")) == before, "...so nothing was changed")
    check(scalar("select count(*) from activity where jurisdiction_id = :j and event = 'support.accessed'", j=w.id["a"]) >= 7, "every request under the grant is logged as support.accessed")
    with owner.begin() as c:
        c.execute(text("delete from support_grants where jurisdiction_id = :j"), {"j": w.id["a"]})


# ---------- 8. platform root: onboarding ----------

def onboarding(w):
    print("platform root: any county, always")
    c = w.id["c"]
    base = f"/platform/counties/{c}"
    root = w.u["root"].client(w.slug["a"])
    check(root.get(f"{base}/permit-types").json() == [], "county C has no admin yet: the root reads its (empty) list")
    made = root.post(f"{base}/permit-types", json={"template": "house"})
    check(made.status_code == 201 and made.json()["draft"]["number"] == 1, "the root creates a permit type from a template in a county with no admin")
    check(root.put(f"{base}/permit-types/house/draft", json={"content": edit_label(made.json()["draft"]["content"], "Plans")}).status_code == 200, "...edits the draft")
    pub = root.post(f"{base}/permit-types/house/publish")
    check(pub.status_code == 200 and pub.json()["current"]["number"] == 1, "...and publishes")
    check(root.get(f"{base}/permit-types/house/versions/1/export").status_code == 200 and root.get(f"{base}/config-templates").status_code == 200, "...and exports and lists templates")
    imp = root.post(f"{base}/permit-types/import", content=yaml.safe_dump({"key": "extra", "name": "Extra", "content": configcontent.blank()}))
    check(imp.status_code == 201, "...and imports")
    rows = events(c)
    check([r["event"] for r in rows] == ["permit_type.created", "config.draft_saved", "config.published", "permit_type.created"], f"the county's activity has the four writes ({[r['event'] for r in rows]})")
    check(all(r["actor_kind"] == "platform" and r["actor_user_id"] == w.u["root"].id for r in rows), "...each as actor_kind platform with the root's id")
    with owner.connect() as cn:
        pe = cn.execute(text("select event, target, payload from platform_events where actor_user_id = :u and event in ('permit_type.created', 'config.draft_saved', 'config.published') and target = :t"),
                        {"u": w.u["root"].id, "t": f"jurisdiction:{c}"}).mappings().all()
    check(len(pe) == 4 and {r["event"] for r in pe} == {"permit_type.created", "config.draft_saved", "config.published"}, "the platform audit log has the same four events")
    check(root.get("/platform/counties/00000000-0000-0000-0000-000000000000/permit-types").status_code == 404, "an unknown county: 404")
    check(w.admin.get(f"{base}/permit-types").status_code == 404, "a county admin (not a root): 404 on the platform routes")
    # a second factor is needed
    cold = w.u["root"].client(w.slug["a"], verified=False)
    check(cold.get(f"{base}/permit-types").status_code == 403 and cold.get(f"{base}/permit-types").json()["detail"] in ("mfa_required", "mfa_setup_required"), "without the second factor: 403 mfa_*")
    # with a county admin present the root may still manage the configuration (founders' decision), and it is logged the same way
    authkit.add_membership(owner, w.u["stranger"], c, "county_admin")
    check(root.get(f"{base}/permit-types").status_code == 200, "county C now has an admin: the root still reads")
    r = root.put(f"{base}/permit-types/house/draft", json={"content": edit_label(made.json()["draft"]["content"], "Plans, second")})
    check(r.status_code == 200 and r.json()["draft"]["number"] == 2, "...and saves a draft")
    r = root.post(f"{base}/permit-types/house/publish")
    check(r.status_code == 200 and r.json()["current"]["number"] == 2, "...and publishes version 2")
    check(root.post(f"{base}/permit-types", json={"template": "commercial_building"}).status_code == 201, "...and creates another permit type")
    check(root.post(f"{base}/permit-types/house/publish").status_code == 409, "...with the same refusals (no draft: 409)")
    rows = events(c)
    check([r["event"] for r in rows][-3:] == ["config.draft_saved", "config.published", "permit_type.created"] and all(r["actor_kind"] == "platform" for r in rows),
          f"the writes with an admin present are in the county's activity as platform ({[r['event'] for r in rows][-3:]})")
    with owner.connect() as cn:
        n = cn.execute(text("select count(*) from platform_events where actor_user_id = :u and target = :t and event in ('permit_type.created', 'config.draft_saved', 'config.published')"),
                       {"u": w.u["root"].id, "t": f"jurisdiction:{c}"}).scalar()
    check(n == 7, f"...and in the platform audit log (7 root writes in C: {n})")
    admin_c = w.u["stranger"].client(w.slug["c"])
    check(admin_c.get("/permit-types/house").json()["current"]["number"] == 2 and admin_c.post("/permit-types/house/publish").status_code == 409, "the county admin sees what the root published")
    # configuration is not application data: the root still sees no application without a grant
    check(root.get("/projects").status_code == 404, "the root's county route /projects without a grant: 404 (config is not application data)")
    check(root.get(f"{base}/projects").status_code in (404, 405), "there is no platform route to applications")


# ---------- 9. activity ----------

def activity_log(w):
    print("activity")
    rows = events(w.id["a"])
    names = [r["event"] for r in rows]
    for event in ("permit_type.created", "permit_type.updated", "config.draft_saved", "config.draft_discarded", "config.published"):
        check(event in names, f"county A's activity has {event}")
    check(names.count("config.published") == 4, f"4 publishes in A (commercial v1, v2, v3, blank v1): {names.count('config.published')}")
    check(all(r["actor_kind"] == "user" and r["actor_user_id"] == w.u["county_admin"].id and r["target_type"] for r in rows), "all by the admin as a user, each naming a target")
    check(len(json.dumps([r["payload"] for r in rows])) < 5000 and "slots\": [" not in json.dumps([r["payload"] for r in rows]), "payloads are small facts, not the content")
    refused_ = scalar("select count(*) from activity where jurisdiction_id = :j and event = 'config.published' and payload->>'version' = '2' and payload->>'key' = :k", j=w.id["a"], k=w.key)
    check(refused_ == 1, "a refused publish (no changes) wrote nothing")
    check(len(events(w.id["b"])) >= 3, "county B's activity has its own import/publish events")


# ---------- clean-up ----------

def cleanup(ids):
    authkit.remove_users(owner)
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_config', 'on', true)"))
        for j in ids:
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
            for t in ("support_grants", "invitations", "memberships"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update projects set permit_type_id = null, config_version_id = null where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update permit_types set current_version_id = null where jurisdiction_id = :j"), {"j": j})
            for t in ("jobs", "files", "versions", "projects", "config_versions", "permit_types", "record_counters"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from jurisdictions where id = :j"), {"j": j})


def main():
    logic()
    content()
    w = None
    try:
        w = build(uuid.uuid4().hex[:6])
        flow(w)
        database(w)
        export_import(w)
        pinning(w)
        roles(w)
        onboarding(w)
        activity_log(w)
    finally:
        cleanup(w.id.values() if w else [])
    left = scalar("select count(*) from jurisdictions where slug like 'cfg-%'") + scalar("select count(*) from permit_types where jurisdiction_id not in (select id from jurisdictions)")
    left += scalar("select count(*) from users where email like '%@authkit.invalid'")
    check(left == 0, "cleanup: the test counties, permit types, versions and users are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
