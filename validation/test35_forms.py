"""T2.2 checks: form schema subset, ui hints, show_if, answer validation (backend/app/formschema.py, permit_config.py
validate-answers, config/templates). No Gemini calls.

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" api python /code/validation/test35_forms.py

The browser's copy of the rules (frontend/lib/forms.ts) is checked against the same cases from the host:
    node validation/test35_forms_ts.cjs

Runs inside the api container (the app through TestClient; the database owner `fyp` for set-up and clean-up). Creates one throwaway county
with users `*@authkit.invalid` and removes everything at the end.
1. The subset: what a form may use is accepted; every feature outside it, and every unknown or misplaced `ui` key, is refused with its path.
2. Answers: hidden fields are dropped and never required, a shown field is required, errors are {path, message}, empties are unanswered.
3. The templates: valid, with sections, help text and a follow-up question; their defaults satisfy their own rules.
4. Parity: forms_parity.json (the cases the browser's code also runs).
5. The API: validate-answers for the draft, a version, and a form being edited; roles; nothing is written.
"""
import json
import shutil
import subprocess
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
from app import config, configcontent, formschema  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []
FIXTURE = Path(__file__).parent / "forms_parity.json"


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


def clone(x):
    return json.loads(json.dumps(x))


def wrap(form):
    return {"form": form, "slots": [], "settings": {}}


BASE = {
    "schema": {"type": "object", "required": ["name"], "properties": {
        "name": {"type": "string", "title": "Name", "maxLength": 100},
        "has_x": {"type": "boolean"},
        "x_kind": {"type": "string", "enum": ["a", "b"]},
        "tags": {"type": "array", "items": {"type": "string", "enum": ["p", "q"]}},
        "box": {"type": "object", "properties": {"w": {"type": "number"}}}}},
    "ui": {"sections": [{"title": "All", "fields": ["name", "has_x", "x_kind"]}],
           "fields": {"x_kind": {"show_if": {"==": [{"var": "has_x"}, True]}}}},
}


# ---------- 1. the subset ----------

def subset():
    print("subset")
    check(configcontent.check(wrap(BASE)) == [], "the base form is valid")
    good = {
        "every type": lambda f: f["schema"]["properties"].update(
            n={"type": "integer", "minimum": 0, "maximum": 9, "default": 3}, d={"type": "string", "format": "date"}, e={"type": "string", "format": "email"},
            code={"type": "string", "pattern": "^[A-Z]{2}[0-9]+$", "maxLength": 10}, on={"type": "boolean", "default": True}),
        "widgets and hints": lambda f: f["ui"]["fields"].update(
            name={"widget": "textarea", "help": "Help.", "placeholder": "Type"}, has_x={"widget": "toggle"}, tags={"widget": "checkbox", "labels": {"p": "Pea"}},
            x_kind={"widget": "radio", "labels": {"a": "Ay"}, "show_if": {"==": [{"var": "has_x"}, True]}}),
        "a group field with a condition": lambda f: f["ui"]["fields"].update({"box.w": {"show_if": {"var": "has_x"}, "help": "Width."}}),
        "order": lambda f: f["ui"].update(order=["tags", "name"]),
    }
    for what, change in good.items():
        f = clone(BASE)
        change(f)
        found = configcontent.check(wrap(f))
        check(found == [], f"accepted: {what} {found[:1]}")
    def prop(**kw):
        return lambda f: f["schema"]["properties"].update(kw)

    def field_ui(**kw):
        return lambda f: f["ui"]["fields"].update(kw)

    refusals = {
        "oneOf on a field": (lambda f: f["schema"]["properties"]["name"].update(oneOf=[{"type": "string"}]), "properties/name/oneOf", "not supported"),
        "anyOf on the form": (lambda f: f["schema"].update(anyOf=[{"type": "object"}]), "form/schema/anyOf", "not supported"),
        "allOf on a field": (lambda f: f["schema"]["properties"]["name"].update(allOf=[{"type": "string"}]), "properties/name/allOf", "not supported"),
        "if/then": (lambda f: f["schema"].update({"if": {}, "then": {}}), "form/schema/if", "not supported"),
        "additionalProperties": (lambda f: f["schema"].update(additionalProperties=False), "form/schema/additionalProperties", "not supported"),
        "patternProperties": (lambda f: f["schema"].update(patternProperties={}), "form/schema/patternProperties", "not supported"),
        "$defs": (lambda f: f["schema"].update({"$defs": {}}), "form/schema/$defs", "not supported"),
        "a local $ref": (prop(x={"$ref": "#/properties/name"}), "properties/x", "type"),
        "a remote $ref": (prop(x={"$ref": "http://example.invalid/s.json"}), "form/schema", "local references"),
        "a list of types": (lambda f: f["schema"]["properties"]["name"].update(type=["string", "null"]), "properties/name/type", "type"),
        "an array of objects": (prop(x={"type": "array", "items": {"type": "object"}}), "properties/x/items", "list of choices"),
        "an array without choices": (prop(x={"type": "array", "items": {"type": "string"}}), "properties/x/items", "list of choices"),
        "uniqueItems": (lambda f: f["schema"]["properties"]["tags"].update(uniqueItems=True), "properties/tags/uniqueItems", "not supported"),
        "enum on a number": (prop(x={"type": "number", "enum": [1, 2]}), "properties/x/enum", "not supported"),
        "const": (lambda f: f["schema"]["properties"]["name"].update(const="x"), "properties/name/const", "not supported"),
        "exclusiveMinimum": (prop(x={"type": "number", "exclusiveMinimum": 0}), "properties/x/exclusiveMinimum", "not supported"),
        "format uri": (lambda f: f["schema"]["properties"]["name"].update(format="uri"), "properties/name/format", "one of"),
        "format with options": (lambda f: f["schema"]["properties"]["x_kind"].update(format="date"), "properties/x_kind/format", "cannot also"),
        "a group inside a group": (lambda f: f["schema"]["properties"]["box"]["properties"].update(z={"type": "object", "properties": {}}), "box/properties/z/type", "one level"),
        "an empty group": (prop(g={"type": "object", "properties": {}}), "properties/g/properties", "needs properties"),
        "a bad field name": (prop(**{"bad-name": {"type": "string"}}), "properties/bad-name", "field name"),
        "a dotted field name": (prop(**{"a.b": {"type": "string"}}), "properties/a.b", "field name"),
        "a field with no type": (prop(x={"title": "X"}), "properties/x/type", "type"),
        "the form is not an object": (lambda f: f["schema"].update(type="array"), "form/schema/type", "object"),
        "required names a missing field": (lambda f: f["schema"].update(required=["nope"]), "form/schema/required", "required lists"),
        "minLength above maxLength": (lambda f: f["schema"]["properties"]["name"].update(minLength=200), "properties/name/minLength", "more than"),
        "maxLength too large": (lambda f: f["schema"]["properties"]["name"].update(maxLength=10 ** 6), "properties/name/maxLength", "from 0 to"),
        "minimum above maximum": (prop(x={"type": "number", "minimum": 5, "maximum": 1}), "properties/x/minimum", "more than"),
        "minItems above the choices": (lambda f: f["schema"]["properties"]["tags"].update(minItems=5), "properties/tags/minItems", "whole number"),
        "a pattern with a look-ahead": (lambda f: f["schema"]["properties"]["name"].update(pattern="(?=a)a"), "properties/name/pattern", "look-arounds"),
        "a pattern with a repeated group": (lambda f: f["schema"]["properties"]["name"].update(pattern="(a+)+"), "properties/name/pattern", "repeated group"),
        "a pattern with a back-reference": (lambda f: f["schema"]["properties"]["name"].update(pattern="(a)\\1"), "properties/name/pattern", "escape"),
        "a pattern that does not compile": (lambda f: f["schema"]["properties"]["name"].update(pattern="[a"), "properties/name/pattern", "regex"),
        "a pattern with no maxLength": (prop(x={"type": "string", "pattern": "^a$"}), "properties/x/maxLength", "maxlength"),
        "a default that breaks the rules": (lambda f: f["schema"]["properties"]["has_x"].update(default="yes"), "properties/has_x/default", "default"),
        "a default outside the options": (lambda f: f["schema"]["properties"]["x_kind"].update(default="z"), "properties/x_kind/default", "default"),
        "an unknown ui key": (lambda f: f["ui"].update(layout="wide"), "form/ui/layout", "not supported"),
        "an unknown hint": (field_ui(name={"color": "red"}), "form/ui/fields/name/color", "not supported"),
        "hints for a field that does not exist": (field_ui(nope={"help": "x"}), "form/ui/fields/nope", "not a field"),
        "hints for a missing group field": (field_ui(**{"box.q": {"help": "x"}}), "form/ui/fields/box.q", "not a field"),
        "a widget that does not fit": (field_ui(name={"widget": "radio"}), "form/ui/fields/name/widget", "widget"),
        "a widget on a group": (field_ui(box={"widget": "text"}), "form/ui/fields/box/widget", "group"),
        "a text widget for a date": (lambda f: (f["schema"]["properties"].update(d={"type": "string", "format": "date"}), f["ui"]["fields"].update(d={"widget": "text"})),
                                     "form/ui/fields/d/widget", "date"),
        "a placeholder on a yes/no": (field_ui(has_x={"placeholder": "x"}), "form/ui/fields/has_x/placeholder", "placeholder"),
        "labels on a text field": (field_ui(name={"labels": {"a": "A"}}), "form/ui/fields/name/labels", "options"),
        "labels for a choice that is not offered": (field_ui(x_kind={"labels": {"zzz": "Z"}}), "form/ui/fields/x_kind/labels", "labels"),
        "help that is not text": (field_ui(name={"help": 3}), "form/ui/fields/name/help", "text"),
        "a condition that reads a later field": (field_ui(name={"show_if": {"==": [{"var": "x_kind"}, "a"]}}), "form/ui/fields/name/show_if", "before"),
        "a condition that reads itself": (field_ui(x_kind={"show_if": {"==": [{"var": "x_kind"}, "a"]}}), "form/ui/fields/x_kind/show_if", "itself"),
        "a condition that reads an unknown field": (field_ui(x_kind={"show_if": {"var": "nope"}}), "form/ui/fields/x_kind/show_if", "not a field"),
        "a condition that reads a group": (field_ui(x_kind={"show_if": {"var": "box"}}), "form/ui/fields/x_kind/show_if", "not a field that comes before"),
        "a condition with an unknown operator": (field_ui(x_kind={"show_if": {"+": [1, 2]}}), "form/ui/fields/x_kind/show_if", "unknown operator"),
        "a condition that is not a rule": (field_ui(x_kind={"show_if": "yes"}), "form/ui/fields/x_kind/show_if", "rule"),
        "a field in two sections": (lambda f: f["ui"]["sections"].append({"title": "Again", "fields": ["name"]}), "form/ui/sections/1/fields", "more than one"),
        "a section with no title": (lambda f: f["ui"]["sections"][0].pop("title"), "form/ui/sections/0/title", "title"),
        "a section with no fields": (lambda f: f["ui"]["sections"][0].update(fields=[]), "form/ui/sections/0/fields", "fields"),
        "a section naming an unknown field": (lambda f: f["ui"]["sections"][0].update(fields=["nope"]), "form/ui/sections/0/fields", "fields"),
        "an unknown section key": (lambda f: f["ui"]["sections"][0].update(color="red"), "form/ui/sections/0/color", "not supported"),
        "order naming an unknown field": (lambda f: f["ui"].update(order=["nope"]), "form/ui/order", "order"),
        "order naming a field twice": (lambda f: f["ui"].update(order=["name", "name"]), "form/ui/order", "once"),
    }
    wrong = []
    for what, (change, path, words) in refusals.items():
        f = clone(BASE)
        change(f)
        found = configcontent.check(wrap(f))
        if not any(path in p["path"] and words in p["message"].lower() for p in found):
            wrong.append(f"{what}: wanted {path!r} / {words!r}, got {found[:2]}")
    check(not wrong, f"all {len(refusals)} features outside the subset are refused with a path and message " + "; ".join(wrong))
    f = clone(BASE)
    f["schema"]["properties"]["tags"]["items"]["enum"] = ["p", "p"]
    check(any("different texts" in p["message"] for p in configcontent.check(wrap(f))), "refused: the same option twice")
    check(all(set(p) == {"path", "message"} for p in configcontent.check(wrap({"schema": {"type": "object", "properties": {"a": {"oneOf": []}}}, "ui": {"x": 1}}))),
          "problems are {path, message}")


# ---------- 2. answers ----------

def answers():
    print("answers")
    form = clone(BASE)
    form["schema"]["properties"]["x_kind"] = {"type": "string", "enum": ["a", "b"]}
    form["schema"]["required"] = ["name", "x_kind"]
    v = formschema.validate
    check(v(form, {}) == [{"path": "name", "message": "This field is required."}], "x_kind is hidden (has_x is not answered): only name is required")
    check(v(form, {"name": "n", "has_x": True}) == [{"path": "x_kind", "message": "This field is required."}], "x_kind is shown and required when has_x is true")
    check(v(form, {"name": "n", "has_x": False}) == [], "has_x false: x_kind is hidden, so not required")
    check(v(form, {"name": "n", "has_x": False, "x_kind": "zzz"}) == [], "a hidden field's answer is dropped before checking")
    visible, shown = formschema.resolve(form, {"name": "n", "has_x": False, "x_kind": "a"})
    check("x_kind" not in visible and "x_kind" not in shown and visible["name"] == "n", "resolve: the hidden field is neither visible nor shown")
    check(v(form, {"name": "n", "has_x": True, "x_kind": "zzz"}) == [{"path": "x_kind", "message": "Choose one of the listed options."}], "a shown field is checked")
    check(v(form, {"name": "", "has_x": None, "tags": []}) == [{"path": "name", "message": "This field is required."}], "\"\", null and [] are unanswered")
    check(v(form, {"name": "n", "has_x": False}) == [] and v(form, {"name": "n", "has_x": False, "box": {}}) == [], "an empty group is fine")
    check(v(form, {"name": "n", "nope": 1}) == [{"path": "nope", "message": "Not a field of this form."}], "an unknown answer is an error")
    check(v(form, {"name": "n" * 101}) == [{"path": "name", "message": "Use at most 100 characters."}], "one message per field, in plain words")
    long_form = {"schema": {"type": "object", "properties": {"t": {"type": "string"}}}, "ui": {}}
    check(v(long_form, {"t": "x" * 10_001}) == [{"path": "t", "message": "Use at most 10000 characters."}] and v(long_form, {"t": "x" * 10_000}) == [], "text with no maxLength is limited to 10000 characters")
    check(v(form, [1]) == [{"path": "", "message": "The answers must be an object of field: answer."}], "answers must be an object")
    check(all(set(e) == {"path", "message"} and isinstance(e["message"], str) for e in v(form, {"name": 3, "tags": 4, "box": 5, "zzz": 1})), "errors are {path, message}")
    group = clone(BASE)
    group["schema"]["properties"]["box"]["required"] = ["w"]
    check(v(group, {"name": "n"}) == [{"path": "box/w", "message": "This field is required."}], "a group's required field is required even if the group was not touched")
    group["ui"]["fields"]["box"] = {"show_if": {"var": "has_x"}}
    check(v(group, {"name": "n"}) == [] and v(group, {"name": "n", "has_x": True}) == [{"path": "box/w", "message": "This field is required."}], "a hidden group hides its required fields")
    chain = {"schema": {"type": "object", "required": ["a", "b", "c"], "properties": {k: {"type": "string"} for k in "abc"}},
             "ui": {"fields": {"b": {"show_if": {"==": [{"var": "a"}, "x"]}}, "c": {"show_if": {"==": [{"var": "b"}, "y"]}}}}}
    check(v(chain, {"a": "z", "b": "y"}) == [] and [e["path"] for e in v(chain, {"a": "x"})] == ["b"], "a hidden field also hides what depends on it")
    check(formschema.layout(form)[0] == {"title": "All", "description": None, "fields": ["name", "has_x", "x_kind"]}
          and formschema.layout(form)[1] == {"title": None, "description": None, "fields": ["tags", "box"]}, "layout: sections first, the rest after in one untitled section")


# ---------- 3. templates ----------

def templates():
    print("templates")
    found = configcontent.templates()
    for key in ("commercial_building", "house"):
        t = found[key]["content"]
        form = t["form"]
        ui = form["ui"]
        check(configcontent.check(t) == [], f"{key}: valid")
        check(len(ui.get("sections", [])) >= 2, f"{key}: the form has sections")
        check(any("help" in h for h in ui["fields"].values()), f"{key}: some fields have help text")
        follow = [p for p, h in ui["fields"].items() if "show_if" in h]
        check(len(follow) >= 1, f"{key}: a follow-up question appears only when its trigger says so ({follow})")
        props = form["schema"]["properties"]
        check(all(r in props for r in form["schema"].get("required", [])), f"{key}: required fields exist")
        defaults = {n: s["default"] for n, s in props.items() if "default" in s}
        needed = {r: "x" for r in form["schema"].get("required", [])}      # every required field answered with plain text
        errors = formschema.validate(form, {**defaults, **needed})
        check(errors == [], f"{key}: the defaults plus the required fields satisfy the form ({errors})")
        shown_with = formschema.resolve(form, {**defaults, **needed})[1]
        shown_without = formschema.resolve(form, {**defaults, "new_foundations": False, **needed})[1]
        check("foundation_type" in shown_with and "foundation_type" not in shown_without, f"{key}: foundation type shows when there are new foundations and hides when not")
    cb = found["commercial_building"]["content"]["form"]
    check("previous_submission_note" in formschema.resolve(cb, {"submission_type": "resubmittal"})[1]
          and "previous_submission_note" not in formschema.resolve(cb, {"submission_type": "initial"})[1], "commercial: the note about changes shows only for a resubmittal")
    check(formschema.validate(cb, {"name": "N", "address": "A", "scope": "S", "foundation_type": "nonsense", "new_foundations": False}) == [], "commercial: a hidden foundation type is dropped")


# ---------- 4. parity ----------

def parity():
    print("parity")
    data = json.loads(FIXTURE.read_text(encoding="utf-8"))
    from app import jsonlogic
    check(len(data["cases"]) >= 30 and len(data["rules"]) >= 40, f"the fixture has {len(data['cases'])} cases and {len(data['rules'])} rules")
    for c in data["cases"]:
        got = formschema.validate(c["form"], c["answers"])
        check(got == c["errors"], f"errors: {c['name']}")
        if isinstance(c["answers"], dict):
            check(formschema.resolve(c["form"], c["answers"])[1] == c["shown"], f"shown: {c['name']}")
    for r in data["rules"]:
        check(jsonlogic.evaluate(r["rule"], r["answers"]) is r["result"], f"rule {json.dumps(r['rule'])} over {json.dumps(r['answers'])}")
    node = shutil.which("node")
    if node:
        run = subprocess.run([node, str(Path(__file__).parent / "test35_forms_ts.cjs")], capture_output=True, text=True)
        check(run.returncode == 0, f"the browser's code gives the same results: {run.stdout.strip()[-80:]}")
    else:
        print("  (node is not in this container: run `node validation/test35_forms_ts.cjs` on the host for the browser side)")


# ---------- 5. the API ----------

class World:
    pass


def build(suffix):
    w = World()
    w.slug, w.id = f"frm-{suffix}", str(uuid.uuid4())
    with owner.begin() as c:
        c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"),
                  {"i": w.id, "n": f"Forms {w.slug}", "s": w.slug})
    mk = authkit.new_user
    w.u = {r: mk(owner, r.replace("_", ""), name=f"Name {r}") for r in ("county_admin", "reviewer", "outside_reviewer", "applicant", "stranger")}
    w.u["root"] = mk(owner, "root", name="Name root", root=True)
    for role in ("county_admin", "reviewer"):
        authkit.add_membership(owner, w.u[role], w.id, role)
    w.admin = w.u["county_admin"].client(w.slug)
    pid = w.admin.post("/projects", json={"name": "frm-existing", "jurisdiction": "x", "permit_type": "free text"}).json()["id"]
    authkit.add_membership(owner, w.u["outside_reviewer"], w.id, "outside_reviewer", {"applications": [pid], "disciplines": ["structural"]})
    with owner.begin() as c:
        c.execute(text("update projects set owner_user_id = :u where id = :p"), {"u": w.u["applicant"].id, "p": pid})
    return w


def activity_count(w):
    return scalar("select count(*) from activity where jurisdiction_id = :j", j=w.id)


def api(w):
    print("API")
    admin = w.admin
    created = admin.post("/permit-types", json={"template": "commercial_building"})
    check(created.status_code == 201, "a permit type from the commercial template")
    key = "commercial_building"
    url = f"/permit-types/{key}/validate-answers"
    r = admin.post(url, json={"answers": {}})
    body = r.json()
    check(r.status_code == 200 and body["ok"] is False and body["source"] == {"state": "draft", "number": 1}, "validate-answers on the draft: not ok, source is the draft")
    check({e["path"] for e in body["errors"]} == {"name", "address", "scope"} and all(set(e) == {"path", "message"} for e in body["errors"]), "...the missing required fields, as {path, message}")
    good = {"name": "A building", "address": "1 Main St", "scope": "A new office building"}
    check(admin.post(url, json={"answers": good}).json()["errors"] == [] and admin.post(url, json={"answers": good}).json()["ok"] is True, "valid answers: ok, no errors")
    r = admin.post(url, json={"answers": {**good, "new_foundations": True, "foundation_type": "nonsense"}}).json()
    check([e["path"] for e in r["errors"]] == ["foundation_type"], "a follow-up that is shown is checked by the server")
    r = admin.post(url, json={"answers": {**good, "new_foundations": False, "foundation_type": "nonsense"}}).json()
    check(r["ok"] is True, "...and dropped when its trigger says no")
    check(admin.post(url, json={"answers": {**good, "cycle": 0, "risk_category": "V", "zzz": 1}}).json()["errors"] ==
          [{"path": "zzz", "message": "Not a field of this form."}, {"path": "risk_category", "message": "Choose one of the listed options."}, {"path": "cycle", "message": "Must be at least 1."}],
          "errors name the field and say what is wrong")
    check(admin.post(url, json={"answers": "x"}).status_code == 422 and admin.post(url, json={}).status_code == 422, "answers that are not an object are 422")
    check(admin.post(url, json={"answers": {"name": "x" * 300_000}}).status_code == 422, "answers over the size limit are 422")
    # the form being edited (not saved) is checked instead of the stored one
    detail = admin.get(f"/permit-types/{key}").json()
    content = clone(detail["draft"]["content"])
    content["form"]["schema"]["required"].append("occupancy")
    r = admin.post(url, json={"answers": good, "form": content["form"]})
    check(r.status_code == 200 and [e["path"] for e in r.json()["errors"]] == ["occupancy"] and r.json()["source"] is None, "a form sent along (a preview of unsaved edits) is used")
    content["form"]["schema"]["properties"]["name"]["oneOf"] = [{"type": "string"}]
    r = admin.post(url, json={"answers": good, "form": content["form"]})
    check(r.status_code == 422 and any("oneOf" in e["path"] for e in r.json()["detail"]["errors"]), "a form outside the subset is 422 with the path")
    check(admin.get(f"/permit-types/{key}").json()["draft"]["content_sha256"] == detail["draft"]["content_sha256"], "nothing was saved by checking")
    r = admin.put(f"/permit-types/{key}/draft", json={"content": content})
    check(r.status_code == 422 and any("oneOf" in e["path"] for e in r.json()["detail"]["errors"]), "saving a draft with a feature outside the subset is refused with the path")
    check(admin.post(f"/permit-types/{key}/publish").status_code == 200, "publish v1")
    # a version
    v1 = f"/permit-types/{key}/versions/1/validate-answers"
    check(admin.post(v1, json={"answers": good}).json() == {"ok": True, "errors": [], "source": {"state": "published", "number": 1}}, "version 1: ok, source names the version")
    check(admin.post(f"/permit-types/{key}/versions/9/validate-answers", json={"answers": good}).status_code == 404, "an unknown version is 404")
    check(admin.post("/permit-types/nope/validate-answers", json={"answers": good}).status_code == 404, "an unknown permit type is 404")
    r = admin.post(url, json={"answers": {}}).json()
    check(r["source"] == {"state": "published", "number": 1}, "with no draft, the current version is used")
    # a draft stored before this ticket, outside the subset
    admin.post("/permit-types", json={"template": "house", "key": "old_house"})
    old = clone(admin.get("/permit-types/old_house").json()["draft"]["content"])
    old["form"]["schema"]["properties"]["name"]["oneOf"] = [{"type": "string"}]
    with owner.begin() as c:
        c.execute(text("update config_versions set content = cast(:c as jsonb) where permit_type_id = (select id from permit_types where key = 'old_house' and jurisdiction_id = :j)"),
                  {"c": json.dumps(old), "j": w.id})
    r = admin.post("/permit-types/old_house/validate-answers", json={"answers": {}})
    check(r.status_code == 422 and "outside what forms support" in r.json()["detail"]["message"], "a stored form outside the subset is reported, not run")
    # nothing written by validate-answers
    mark = activity_count(w)
    for _ in range(3):
        admin.post(url, json={"answers": good})
        admin.post(v1, json={"answers": {}})
    check(activity_count(w) == mark, "validate-answers writes no activity")
    # roles
    reviewer = w.u["reviewer"].client(w.slug)
    check(reviewer.post(url, json={"answers": good}).status_code == 200 and reviewer.post(v1, json={"answers": good}).status_code == 200, "a reviewer may check answers (config.read)")
    for role in ("outside_reviewer", "applicant"):
        c = w.u[role].client(w.slug)
        check(c.post(url, json={"answers": good}).status_code == 403, f"{role}: 403")
    check(w.u["stranger"].client(w.slug).post(url, json={"answers": good}).status_code == 404, "no membership: 404")
    from fastapi.testclient import TestClient
    from app.main import app
    check(TestClient(app, headers={"X-Jurisdiction": w.slug}).post(url, json={"answers": good}).status_code == 401, "no session: 401")
    root = w.u["root"].client(w.slug)
    r = root.post(f"/platform/counties/{w.id}/permit-types/{key}/validate-answers", json={"answers": {}})
    check(r.status_code == 200 and not r.json()["ok"], "the platform root can check answers for any county")
    check(w.u["root"].client(w.slug).post(url, json={"answers": good}).status_code == 404, "...but a root without a grant has no county route (404)")


# ---------- clean-up ----------

def cleanup(ids):
    authkit.remove_users(owner)
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_config', 'on', true)"))
        for j in ids:
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
            for t in ("support_grants", "invitations", "memberships"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update permit_types set current_version_id = null where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update projects set permit_type_id = null, config_version_id = null where jurisdiction_id = :j"), {"j": j})
            for t in ("jobs", "files", "versions", "projects", "config_versions", "permit_types"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from jurisdictions where id = :j"), {"j": j})


def main():
    subset()
    answers()
    templates()
    parity()
    w = None
    try:
        w = build(uuid.uuid4().hex[:6])
        api(w)
    finally:
        cleanup([w.id] if w else [])
    left = scalar("select count(*) from jurisdictions where slug like 'frm-%'") + scalar("select count(*) from users where email like '%@authkit.invalid'")
    check(left == 0, "cleanup: the test county, permit types and users are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
