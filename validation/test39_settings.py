"""T2.7 checks: county settings (`jurisdiction_settings`, `record_counters`, `backend/app/settingscontent.py`, `county_settings.py`,
`config/schemas/jurisdiction_settings.schema.json`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test39_settings.py

Runs inside the api container (the app through TestClient; the database owner `fyp` for set-up and clean-up). Creates three throwaway
counties (A: admin and staff, B: another county, C: no admin, for the platform root) with one user per role, and removes everything at the end.
1. Content: the schema and the extra checks (dates, overlapping editions, unknown editions, unseeded editions are warnings, number formats,
   colour contrast, email placeholders); `adopted_on` (edges, gaps, two codes); record number formats and counter keys; `due_date` (weekends,
   holidays, calendar days); safe placeholder substitution.
2. Database: history rows cannot be changed or deleted (app role and owner), row-level security on both tables, the app role cannot delete counters.
3. API flow: save, history, versions, identical save refused, stale `base_version` refused, errors with paths, warnings, `GET /settings/adopted?date=`.
4. Logo: PNG and JPEG accepted and served; SVG, other formats, too big, too small refused; a save cannot set a logo; stored per county.
5. Record numbers: the format, one counter per stem, a new year restarts it, a rolled-back create gives the number back, parallel creates (threads,
   real transactions) give unique gap-free numbers, the preview takes none, the database refuses a repeated number.
6. Due days: the county's settings with holidays through `due_date_for`.
7. Email: a county's subject and intro reach the mail, placeholders are filled safely, nothing else is evaluated, HTML is escaped, other templates and
   other counties are untouched.
8. Roles: admin writes; lead and reviewer read; outside reviewer and applicant 403 (but see branding and the logo); stranger 404; no session 401;
   a root under a support grant reads only.
9. Platform root: reads and writes any county's settings (also one with no admin), logged in the platform audit log and in the county's activity as
   `platform`; not without the second factor; not a county admin.
10. Agents: `ctx.application["adopted_codes"]` for the day the application was created; `ctx.code()` without an edition uses it.
"""
import io
import json
import sys
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.exc import DBAPIError, IntegrityError  # noqa: E402

import authkit  # noqa: E402
from app import config, county_settings, mailer, settingscontent as sc, storage  # noqa: E402
from app.context import Context  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.main import app  # noqa: E402
from app.models import Version  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


def rows(sql, **params):
    with owner.connect() as c:
        return [dict(r) for r in c.execute(text(sql), params).mappings()]


def refused(run, words):
    try:
        run()
    except (DBAPIError, IntegrityError) as e:
        return any(w in str(e) for w in words)
    return False


def png(side=32, color=180):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, side, side), False)
    pix.clear_with(color)
    return pix.tobytes("png")


def jpeg(side=32):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, side, side), False)
    pix.clear_with(120)
    return pix.tobytes("jpeg")


# ---------- 1. content ----------

def good():
    return {
        "branding": {"display_name": "Test County Building Division", "primary_color": "#0f62fe", "contact_email": "permits@example.invalid",
                     "contact_phone": "(555) 010-0100", "address": "1 Example Way, Testville"},
        "codes": [
            {"code": "CBC", "edition": "2019", "effective_from": "2020-01-01", "effective_to": "2022-12-31",
             "amendments_note": "Local amendments to chapter 16 are listed on the county site.", "amendments_url": "https://example.invalid/amendments"},
            {"code": "CBC", "edition": "2022", "effective_from": "2023-01-01"},
            {"code": "IRC", "edition": "2021", "effective_from": "2022-01-01", "effective_to": None},
        ],
        "numbering": {"format": "{type}-{yyyy}-{seq:5}", "types": {"commercial_building": {"prefix": "BLD"}, "house": {"prefix": "RES", "format": "{type}{yy}/{seq:4}"}}},
        "due_days": {"default": {"first_review": {"days": 10, "calendar": "business"}, "resubmittal": {"days": 5, "calendar": "business"}},
                     "types": {"house": {"first_review": {"days": 15, "calendar": "calendar"}}},
                     "holidays": [{"date": "2026-11-26", "name": "Thanksgiving"}, {"date": "2026-12-25", "name": "Christmas"}]},
        "emails": {"invite": {"subject": "{county}: your invitation", "intro": "Welcome to {county}. {inviter} added you as {role}."}},
    }


def content():
    print("content")
    c = good()
    errors, warnings = sc.check(c, {"commercial_building", "house"})
    check(errors == [] and warnings == [], f"a full, valid content has no errors or warnings ({errors} {warnings})")
    check(sc.check({}) == ([], []), "an empty content is valid (platform defaults apply)")
    check(sc.sha256(c) == sc.sha256(json.loads(json.dumps(c, sort_keys=True))) and sc.canonical({"b": 1, "a": [1]}) == '{"a":[1],"b":1}', "the hash is over canonical JSON")
    check(sc.changed_sections({"codes": []}, {"codes": [1], "numbering": {}}) == ["codes", "numbering"] and sc.changed_sections(None, {}) == [], "changed_sections names the parts that differ")

    def after(change, keys=None):
        x = json.loads(json.dumps(c))
        change(x)
        return sc.check(x, keys)

    def has(result, where, words, which=0):
        return any(where in p["path"] and words in p["message"].lower() for p in result[which])

    cases = {
        "an unknown part": (lambda x: x.update(extra=1), "", "additional", 0),
        "a bad colour": (lambda x: x["branding"].update(primary_color="blue"), "primary_color", "match", 0),
        "a pale colour (contrast)": (lambda x: x["branding"].update(primary_color="#ffff00"), "primary_color", "contrast", 0),
        "a bad contact email": (lambda x: x["branding"].update(contact_email="nope"), "contact_email", "match", 0),
        "a bad phone": (lambda x: x["branding"].update(contact_phone="call me"), "contact_phone", "match", 0),
        "a logo set by a save": (lambda x: x["branding"].update(logo={"sha256": "a" * 64, "content_type": "image/png", "size": 5}), "branding/logo", "uploading", 0),
        "a date that is not real": (lambda x: x["codes"][0].update(effective_from="2020-02-30"), "effective_from", "not a real date", 0),
        "an end before the start": (lambda x: x["codes"][1].update(effective_to="2022-01-01"), "effective_to", "before the start", 0),
        "overlapping editions of one code": (lambda x: x["codes"][0].update(effective_to="2023-06-30"), "codes/1", "still in force", 0),
        "an edition still in force when the next starts": (lambda x: x["codes"][0].update(effective_to=None), "codes/1", "still in force", 0),
        "an unknown edition of a known code": (lambda x: x["codes"][1].update(edition="2099"), "codes/1/edition", "not a known edition", 0),
        "an edition with a bad shape": (lambda x: x["codes"][1].update(edition="20 22"), "codes/1/edition", "match", 0),
        "an amendments link that is not http": (lambda x: x["codes"][0].update(amendments_url="javascript:alert(1)"), "amendments_url", "", 0),
        "a note that is too long": (lambda x: x["codes"][0].update(amendments_note="x" * 601), "amendments_note", "long", 0),
        "no sequence in the format": (lambda x: x["numbering"].update(format="{type}-{yyyy}"), "numbering/format", "exactly one", 0),
        "two sequences": (lambda x: x["numbering"].update(format="{seq}-{seq:3}"), "numbering/format", "exactly one", 0),
        "an unknown token": (lambda x: x["numbering"].update(format="{type}-{day}-{seq:3}"), "numbering/format", "tokens", 0),
        "a bad character in the format": (lambda x: x["numbering"].update(format="BLD #{seq:3}"), "numbering/format", "tokens", 0),
        "too many digits": (lambda x: x["numbering"].update(format="{seq:11}"), "numbering/format", "1 to 10", 0),
        "a type's bad format": (lambda x: x["numbering"]["types"]["house"].update(format="{type}"), "numbering/types/house/format", "exactly one", 0),
        "a prefix in lower case": (lambda x: x["numbering"]["types"]["house"].update(prefix="res"), "prefix", "match", 0),
        "numbers that could be too long": (lambda x: x["numbering"].update(format="{type}-{type}-{type}-{type}-{yyyy}-{seq:10}"), "numbering/format", "longer than", 0),
        "0 days": (lambda x: x["due_days"]["default"]["first_review"].update(days=0), "days", "minimum", 0),
        "a calendar kind that does not exist": (lambda x: x["due_days"]["default"]["first_review"].update(calendar="lunar"), "calendar", "lunar", 0),
        "a holiday twice": (lambda x: x["due_days"]["holidays"].append({"date": "2026-12-25"}), "holidays/2", "twice", 0),
        "a holiday that is not a date": (lambda x: x["due_days"]["holidays"].append({"date": "2026-13-01"}), "holidays/2", "not a real date", 0),
        "an email template that cannot be reworded": (lambda x: x["emails"].update(password_reset={"subject": "x"}), "emails/password_reset", "cannot be reworded", 0),
        "an unknown placeholder": (lambda x: x["emails"]["invite"].update(intro="Hi {link}"), "emails/invite/intro", "unknown placeholder", 0),
        "template syntax": (lambda x: x["emails"]["invite"].update(intro="{{ 7*7 }}"), "emails/invite/intro", "", 0),
        "a stray brace": (lambda x: x["emails"]["invite"].update(subject="Hi {county"), "emails/invite/subject", "placeholder", 0),
        "a line break in a subject": (lambda x: x["emails"]["invite"].update(subject="Hi\nBcc: x@y.z"), "emails/invite/subject", "one line", 0),
        "an empty subject": (lambda x: x["emails"]["invite"].update(subject="  "), "emails/invite/subject", "empty", 0),
        "an intro that is too long": (lambda x: x["emails"]["invite"].update(intro="x" * 501), "emails/invite/intro", "long", 0),
    }
    for name, (change, where, words, which) in cases.items():
        r = after(change)
        check(has(r, where, words, which), f"refused: {name} ({[p['path'] + ': ' + p['message'][:50] for p in r[0]][:2]})")
    r = after(lambda x: x["codes"][0].update(edition="2013"))
    check(r[0] == [] and has(r, "codes/0/edition", "no entries", 1), "a known edition the library does not hold (CBC 2013) is a warning, not an error")
    r = after(lambda x: x["codes"].append({"code": "NEC", "edition": "2020", "effective_from": "2021-01-01"}))
    check(r[0] == [] and has(r, "codes/3/code", "not in the code library", 1), "a code the library does not know (NEC) is kept, with a warning")
    r = after(lambda x: x["numbering"]["types"].update(ghost={"prefix": "GHO"}), {"commercial_building", "house"})
    check(r[0] == [] and has(r, "numbering/types/ghost", "not one of", 1), "a setting for a permit type the county does not have is a warning")
    r = after(lambda x: x["numbering"]["types"]["house"].pop("prefix"), {"house"})
    check(r[0] == [] and has(r, "house/prefix", "no prefix is set", 1), "{type} with no prefix is a warning: the default prefix is used")
    check(sc.check([], None)[0] and sc.check({"a": object()}, None)[0], "content that is not an object or not JSON is refused")
    check(sc.check({"emails": {"invite": {"intro": "x" * 5}}, "pad": "x" * 300_000}, None)[0], "content over the size limit is refused")

    print("adopted codes on a date")
    on = lambda d: sc.adopted_on(c, date.fromisoformat(d))
    check(on("2022-12-31")["CBC"]["edition"] == "2019" and on("2023-01-01")["CBC"]["edition"] == "2022", "CBC: 2019 up to and including 2022-12-31, 2022 from 2023-01-01")
    check(on("2020-01-01")["CBC"]["edition"] == "2019" and "CBC" not in on("2019-12-31"), "the first day is included; the day before is not adopted")
    check(on("2030-01-01")["CBC"]["edition"] == "2022" and on("2022-01-01")["IRC"]["edition"] == "2021" and "IRC" not in on("2021-12-31"), "no end date: still in force; IRC from 2022-01-01")
    check(set(on("2024-05-05")) == {"CBC", "IRC"} and on("2019-01-01") == {}, "one entry per code in force; none before anything was adopted")
    e = on("2021-06-01")["CBC"]
    check(e["amendments_note"].startswith("Local amendments") and e["amendments_url"] == "https://example.invalid/amendments" and e["effective_to"] == "2022-12-31",
          "the entry carries its amendments note, link and dates")
    check(sc.adopted_on(c, datetime(2022, 12, 31, 23, 59, tzinfo=timezone.utc)) == on("2022-12-31") and sc.adopted_on({}, date(2024, 1, 1)) == {} and sc.adopted_on(None, date(2024, 1, 1)) == {},
          "a datetime counts by its date; empty settings adopt nothing")
    check(json.loads(json.dumps(on("2024-05-05"))) == on("2024-05-05"), "the result is plain JSON data (what an agent gets)")
    twice = {"codes": [{"code": "X", "edition": "1", "effective_from": "2020-01-01"}, {"code": "X", "edition": "2", "effective_from": "2021-01-01"}]}
    check(sc.adopted_on(twice, date(2022, 1, 1))["X"]["edition"] == "2", "if two were in force (never saved), the later start wins, always the same")

    print("record number formats")
    d = date(2026, 3, 9)
    check(sc.record_number("{type}-{yyyy}-{seq:5}", "BLD", d, 7) == "BLD-2026-00007", "{type}-{yyyy}-{seq:5}: BLD-2026-00007")
    check(sc.record_number("{type}-{yy}-{seq:4}", "RES", d, 12) == "RES-26-0012" and sc.record_number("{yyyy}{mm}/{seq}", "X", d, 3) == "202603/3", "{yy}, {mm}, {seq} without a width")
    check(sc.record_number("{seq:3}", "X", d, 12345) == "12345", "a sequence longer than its width is not cut")
    check(sc.counter_key("{type}-{yyyy}-{seq:5}", "BLD", d) == "BLD-2026-#" and sc.counter_key("{type}-{yyyy}-{seq:5}", "BLD", date(2027, 1, 1)) == "BLD-2027-#",
          "the counter key is the number without its sequence: a new year is a new counter")
    check(sc.counter_key("{type}-{seq:5}", "BLD", d) == sc.counter_key("{type}-{seq:5}", "BLD", date(2030, 5, 1)), "a format with no year keeps one counter for ever")
    check(sc.parse_format("{type}-{yyyy}-{seq:5}") is None and sc.parse_format("A_B/C.{seq}") is None and sc.parse_format("") and sc.parse_format(None) and sc.parse_format("{seq}{seq}"),
          "parse_format: valid, and the reasons for the invalid ones")
    check(sc.default_prefix("commercial_building") == "COM" and sc.default_prefix("house") == "HOU" and sc.default_prefix("") == "REC", "a permit type with no prefix: the first three letters of its key")
    check(sc.numbering_for({}, "house") == (sc.DEFAULT_FORMAT, "HOU"), "no settings: the default format {type}-{yy}-{seq:4} (decision D8)")
    check(sc.numbering_for(c, "house") == ("{type}{yy}/{seq:4}", "RES") and sc.numbering_for(c, "commercial_building") == ("{type}-{yyyy}-{seq:5}", "BLD"),
          "a permit type's own format and prefix, else the county's format")
    check(sc.numbering_for(c, "other_type") == ("{type}-{yyyy}-{seq:5}", "OTH"), "another permit type: the county's format with the default prefix")

    print("due dates")
    fri, mon = date(2026, 11, 20), date(2026, 11, 23)
    check(sc.due_date(fri, 1) == mon and sc.due_date(fri, 5) == date(2026, 11, 27) and sc.due_date(fri, 0) == fri, "business days: Friday + 1 is Monday, + 5 is the next Friday, + 0 is the day itself")
    check(sc.due_date(date(2026, 11, 21), 1) == mon and sc.due_date(date(2026, 11, 22), 1) == mon, "a start on Saturday or Sunday: the next Monday is day 1")
    check(sc.due_date(date(2026, 11, 24), 3, "business", [date(2026, 11, 26)]) == date(2026, 11, 30), "Wed + 3 business days with Thursday a holiday: Monday")
    check(sc.due_date(fri, 1, "business", [mon]) == date(2026, 11, 24), "a holiday on the Monday: Tuesday")
    check(sc.due_date(fri, 1, "business", ["2026-11-23", "2026-11-24"]) == date(2026, 11, 25), "holidays may be given as text dates")
    check(sc.due_date(date(2026, 11, 25), 1, "business", [date(2026, 11, 26), date(2026, 11, 27)]) == date(2026, 11, 30), "a holiday and then a weekend are all skipped")
    check(sc.due_date(fri, 10, "calendar", [mon]) == date(2026, 11, 30), "calendar days count weekends and holidays")
    check(sc.due_date(datetime(2026, 11, 20, 23, 30, tzinfo=timezone.utc), 1) == mon and type(sc.due_date(datetime(2026, 11, 20, 9), 1)) is date, "a datetime start gives a date")
    check(sc.due_date(date(2026, 12, 30), 3, "business", [date(2027, 1, 1)]) == date(2027, 1, 5), "across a year end, with a holiday")
    check(all(refused_value(lambda a=a: sc.due_date(fri, *a)) for a in ((-1,), (1.5,), (True,), (1, "lunar"))), "negative, fractional, boolean days and an unknown calendar kind raise")
    check(sc.due_days_for(c, "house", "first_review") == {"days": 15, "calendar": "calendar"} and sc.due_days_for(c, "house", "resubmittal") == {"days": 5, "calendar": "business"}
          and sc.due_days_for(c, "commercial_building", "first_review") == {"days": 10, "calendar": "business"}, "due days: the permit type's own, else the county default, per round")
    check(sc.due_days_for({}, "house", "first_review") is None and sc.due_date_for({}, "house", "first_review", fri) is None, "no due days set: None (nothing invented)")
    check(sc.due_date_for(c, "commercial_building", "first_review", date(2026, 11, 20)) == date(2026, 12, 7) and sc.due_date_for(c, "house", "first_review", date(2026, 12, 20)) == date(2027, 1, 4),
          "due_date_for uses the county's holidays (10 business days from 2026-11-20 skip Thanksgiving; 15 calendar days for a house)")
    check(refused_value(lambda: sc.due_days_for(c, "house", "third")), "an unknown round raises")

    print("email wording")
    ctx = {"county": "Test County", "inviter": "Ann", "role": "reviewer", "days": 7, "link": "https://x.invalid/secret?token=abc", "outside": False, "ends": None}
    check(sc.fill("Welcome to {county}, {inviter}: {days} days", "invite", ctx) == "Welcome to Test County, Ann: 7 days", "placeholders the template offers are filled")
    check(sc.fill("See {link} and {nothing}", "invite", ctx) == "See {link} and {nothing}", "a placeholder the template does not offer stays as written (the link is not leaked)")
    check(sc.fill("{{ 7*7 }} {% if x %}", "invite", ctx) == "{{ 7*7 }} {% if x %}", "template syntax is never evaluated")
    check(sc.fill("{county}", "invite", {"county": "A\nBcc: x@y.z\x00"}) == "A Bcc: x@y.z", "a value with line breaks or control characters becomes one clean line")
    check(sc.fill("{county}", "password_reset", ctx) == "{county}", "a template that cannot be reworded offers nothing")
    check(sc.email_override(c, "invite") == c["emails"]["invite"] and sc.email_override(c, "password_reset") == {} and sc.email_override({}, "invite") == {},
          "the override of a template; none for one that cannot be reworded or when unset")
    plain = mailer.render("invite", ctx)
    check(plain[0] == "You are invited to Test County on Plan Review" and "Hello,\n\nAnn invited you to join Test County on Plan Review as reviewer." in plain[1],
          "with no override the mail is exactly as before")
    subject, body, html = mailer.render("invite", ctx, {"subject": "{county}: welcome <b>", "intro": "Hello from {county} <script>alert(1)</script> {link} {{ 7*7 }}"})
    check(subject == "Test County: welcome <b>", "the county's subject replaces the template's")
    check("Hello from Test County <script>alert(1)</script> {link} {{ 7*7 }}\n\nAnn invited you" in body and "secret?token=abc" not in body.split("Open this link")[0], "the intro comes after the greeting; {link} and Jinja stay literal")
    check("&lt;script&gt;" in html and "<script>" not in html and "{{ 7*7 }}" in html, "in the HTML mail the intro is escaped")
    check(mailer.render("verify_email", {"link": "https://x.invalid", "name": "A", "hours": 1}, {"subject": "pwned", "intro": "x"}) == mailer.render("verify_email", {"link": "https://x.invalid", "name": "A", "hours": 1}),
          "a template that cannot be reworded ignores an override")


def refused_value(run):
    try:
        run()
    except ValueError:
        return True
    return False


# ---------- set-up ----------

class World:
    """Counties A (staff), B (another county) and C (no admin); one user per role."""


def build(suffix):
    w = World()
    w.slug = {k: f"set-{k}-{suffix}" for k in "abc"}
    w.id = {k: str(uuid.uuid4()) for k in "abc"}
    with owner.begin() as c:
        for k in "abc":
            c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"), {"i": w.id[k], "n": f"Settings {w.slug[k]}", "s": w.slug[k]})
    mk = authkit.new_user
    w.u = {r: mk(owner, r.replace("_", ""), name=f"Name {r}") for r in ("county_admin", "review_lead", "reviewer", "outside_reviewer", "applicant", "b_admin", "stranger")}
    w.u["root"] = mk(owner, "root", name="Name root", root=True)
    for role in ("county_admin", "review_lead", "reviewer"):
        authkit.add_membership(owner, w.u[role], w.id["a"], role)
    authkit.add_membership(owner, w.u["b_admin"], w.id["b"], "county_admin")
    w.admin = w.u["county_admin"].client(w.slug["a"])
    w.badmin = w.u["b_admin"].client(w.slug["b"])
    for client in (w.admin, w.badmin):
        for key in ("commercial_building", "house"):
            assert client.post("/permit-types", json={"template": key}).status_code == 201
            assert client.post(f"/permit-types/{key}/publish").status_code == 200
    w.pid = w.admin.post("/projects", json={"name": "set-free-text", "jurisdiction": "x", "permit_type": "free text"}).json()["id"]
    authkit.add_membership(owner, w.u["outside_reviewer"], w.id["a"], "outside_reviewer", {"applications": [w.pid], "disciplines": ["structural"]})
    with owner.begin() as c:
        c.execute(text("update projects set owner_user_id = :u where id = :p"), {"u": w.u["applicant"].id, "p": w.pid})
    return w


def activity_rows(county, like="settings.%"):
    return rows("select event, actor_kind, actor_user_id, target_type, payload from activity where jurisdiction_id = :j and event like :l order by created_at, id", j=county, l=like)


# ---------- 2. database ----------

def database(w):
    print("database")
    a, b = w.id["a"], w.id["b"]
    check(w.admin.put("/settings", json={"content": good()}).status_code == 200, "county A saved settings (version 1)")
    check(w.badmin.put("/settings", json={"content": {"branding": {"display_name": "B County"}}}).status_code == 200, "county B saved settings")
    t = "jurisdiction_settings"
    check(scalar(f"select has_table_privilege('fyp_app','{t}','INSERT') and has_table_privilege('fyp_app','{t}','SELECT')"), "fyp_app may INSERT and SELECT the history")
    check(not scalar(f"select has_table_privilege('fyp_app','{t}','UPDATE') or has_table_privilege('fyp_app','{t}','DELETE') or has_table_privilege('fyp_app','{t}','TRUNCATE')"),
          "fyp_app has no UPDATE, DELETE or TRUNCATE on the history")
    target = scalar(f"select id from {t} where jurisdiction_id = :j limit 1", j=a)
    for what, sql in (("UPDATE", f"update {t} set content = '{{}}' where id = :i"), ("DELETE", f"delete from {t} where id = :i"), ("TRUNCATE", f"truncate {t}")):
        def run(sql=sql):
            with use_jurisdiction(a), Session() as s:
                s.execute(text(sql), {"i": target} if ":i" in sql else {})
                s.commit()
        check(refused(run, ["permission denied"]), f"as fyp_app: {what} is refused")
        def as_owner(sql=sql):
            with owner.begin() as c:
                c.execute(text(sql), {"i": target} if ":i" in sql else {})
        check(refused(as_owner, ["append-only"]), f"as the owner: the trigger refuses {what}")
    check(scalar(f"select count(*) from {t} where jurisdiction_id = :j", j=a) == 1, "the history is intact after the attempts")
    # row-level security
    with use_jurisdiction(a), Session() as s:
        check({r.jurisdiction_id for r in s.execute(text(f"select jurisdiction_id from {t}"))} == {a}, "county A sees only its own settings rows")
        try:
            s.execute(text(f"insert into {t} (id, jurisdiction_id, number, content, content_sha256) values (gen_random_uuid()::text, :b, 99, '{{}}', 'x')"), {"b": b})
            s.commit()
            inserted = True
        except DBAPIError:
            inserted = False
            s.rollback()
        check(not inserted, "inserting a settings row for county B while working for A is refused")
    with Session() as s:
        check(s.execute(text(f"select count(*) from {t}")).scalar() == 0 and s.execute(text("select count(*) from record_counters")).scalar() == 0, "with no county set, both tables show nothing")
    check(w.badmin.get("/settings").json()["content"]["branding"]["display_name"] == "B County" and w.admin.get("/settings").json()["content"]["branding"]["display_name"].startswith("Test County"),
          "each county reads only its own settings through the API")
    check(not scalar("select has_table_privilege('fyp_app','record_counters','DELETE')") and scalar("select has_table_privilege('fyp_app','record_counters','UPDATE')"),
          "the app role may raise a counter but not delete one")
    check(scalar("select relrowsecurity and relforcerowsecurity from pg_class where relname = 'record_counters'") and scalar("select relrowsecurity and relforcerowsecurity from pg_class where relname = 'jurisdiction_settings'"),
          "row-level security is enabled and forced on both tables")
    check(rows("select indexdef from pg_indexes where indexname = 'ix_projects_record_number'")[0]["indexdef"].count("UNIQUE") == 1, "projects.record_number has a unique index per county")


# ---------- 3. API flow ----------

def flow(w):
    print("API flow")
    admin = w.admin
    first = admin.get("/settings").json()
    check(first["version"]["number"] == 1 and first["content"] == good() and first["version"]["created_by"] == "Name county_admin" and first["version"]["actor_kind"] == "user",
          "GET /settings: version 1 with its content, who and when")
    check(first["version"]["changed"] == ["branding", "codes", "numbering", "due_days", "emails"], "version 1 changed every part")
    check({m["key"] for m in first["meta"]["permit_types"]} == {"commercial_building", "house"} and any(e["code"] == "CBC" for e in first["meta"]["editions"])
          and {t["name"] for t in first["meta"]["email_templates"]} == set(mailer.OVERRIDABLE) and first["meta"]["email_templates"][0]["default_subject"].startswith("You are invited"),
          "meta: the county's permit types, the library's editions, the email templates with default subjects")
    check(first["warnings"] == [], "the saved content has no warnings")
    v1 = json.loads(json.dumps(first["content"]))
    # a second save
    changed = json.loads(json.dumps(v1))
    changed["numbering"]["format"] = "{type}-{yy}-{seq:4}"
    r = admin.put("/settings", json={"content": changed, "base_version": 1})
    check(r.status_code == 200 and r.json()["version"]["number"] == 2 and r.json()["version"]["changed"] == ["numbering"], "a save with base_version 1 becomes version 2, changing only numbering")
    check(admin.put("/settings", json={"content": changed}).status_code == 409, "saving the same content again: 409 (no changes)")
    r = admin.put("/settings", json={"content": v1, "base_version": 1})
    check(r.status_code == 409 and "changed by someone else" in r.json()["detail"], "a save against an old version: 409")
    check(admin.put("/settings", json={"content": v1, "base_version": 2}).json()["version"]["number"] == 3, "going back to the earlier content is a new version (3), never an edit of an old one")
    hist = admin.get("/settings/history").json()
    check([h["number"] for h in hist] == [3, 2, 1] and hist[0]["created_by"] == "Name county_admin" and hist[1]["changed"] == ["numbering"] and "content" not in hist[0],
          "history: newest first with who, when and what changed, without the content")
    check(admin.get("/settings/versions/1").json()["content"] == v1 and admin.get("/settings/versions/2").json()["content"] == changed and admin.get("/settings/versions/9").status_code == 404,
          "every old version can be read, unchanged")
    check(hist[2]["content_sha256"] == sc.sha256(v1), "the stored hash is the hash of the content")
    check(admin.get("/settings/history?limit=1").json()[0]["number"] == 3 and admin.get("/settings/history?limit=0").status_code == 422, "history takes a limit (1 to 500)")
    # errors with paths
    bad = json.loads(json.dumps(v1))
    bad["codes"][1]["edition"] = "2099"
    bad["numbering"]["format"] = "{type}"
    r = admin.put("/settings", json={"content": bad, "base_version": 3})
    errs = r.json()["detail"]["errors"]
    check(r.status_code == 422 and {e["path"] for e in errs} == {"codes/1/edition", "numbering/format"} and r.json()["detail"]["message"], f"422 lists every problem with its path ({[e['path'] for e in errs]})")
    check(admin.get("/settings").json()["version"]["number"] == 3, "a refused save changes nothing")
    check(admin.put("/settings", json={"content": "nope"}).status_code == 422 and admin.put("/settings", json={}).status_code == 422, "a body that is not content: 422")
    # warnings pass
    warn = json.loads(json.dumps(v1))
    warn["codes"][0]["edition"] = "2013"
    warn["codes"].append({"code": "NEC", "edition": "2020", "effective_from": "2021-01-01"})
    r = admin.put("/settings", json={"content": warn})
    check(r.status_code == 200 and len(r.json()["warnings"]) == 2 and r.json()["version"]["number"] == 4, "a save with warnings goes through and returns them (version 4)")
    check(admin.put("/settings", json={"content": v1}).json()["version"]["number"] == 5 and admin.get("/settings").json()["warnings"] == [], "the next clean save (version 5) has none")
    # adopted on a date
    ad = admin.get("/settings/adopted", params={"date": "2022-12-31"}).json()
    check(ad["date"] == "2022-12-31" and ad["version"] == 5 and [(c["code"], c["edition"]) for c in ad["codes"]] == [("CBC", "2019"), ("IRC", "2021")]
          and ad["codes"][0]["seeded"] is True and ad["codes"][0]["amendments_url"], "GET /settings/adopted?date=2022-12-31: CBC 2019 and IRC 2021, with amendments and whether the library holds it")
    check([(c["code"], c["edition"]) for c in admin.get("/settings/adopted", params={"date": "2023-01-01"}).json()["codes"]] == [("CBC", "2022"), ("IRC", "2021")], "...and on 2023-01-01: CBC 2022")
    check(admin.get("/settings/adopted", params={"date": "2019-06-01"}).json()["codes"] == [], "...before anything was adopted: an empty list")
    check(admin.get("/settings/adopted").json()["date"] == datetime.now(timezone.utc).date().isoformat(), "no date: today")
    check(admin.get("/settings/adopted", params={"date": "2023-02-30"}).status_code == 422 and admin.get("/settings/adopted", params={"date": "tomorrow"}).status_code == 422, "a date that is not real: 422")
    check(w.badmin.get("/settings/adopted", params={"date": "2023-01-01"}).json()["codes"] == [], "county B adopted nothing")
    # activity
    ev = activity_rows(w.id["a"])
    check([e["event"] for e in ev] == ["settings.saved"] * 5 and all(e["actor_kind"] == "user" and e["actor_user_id"] == w.u["county_admin"].id and e["target_type"] == "settings" for e in ev),
          f"every save wrote settings.saved (5) by the admin ({len(ev)})")
    check(ev[1]["payload"]["version"] == 2 and ev[1]["payload"]["changed"] == ["numbering"] and len(ev[1]["payload"]["sha"]) == 12 and "format" not in json.dumps(ev[1]["payload"]),
          "the event says version, parts changed and a short hash, not the content")
    check(len(activity_rows(w.id["a"], "settings.%")) == 5, "refused and identical saves wrote nothing")
    # concurrent saves
    results = []
    def save(n):
        x = json.loads(json.dumps(v1))
        x["due_days"]["default"]["first_review"]["days"] = 20 + n
        c = w.u["county_admin"].client(w.slug["a"])
        results.append(c.put("/settings", json={"content": x}).status_code)
    threads = [threading.Thread(target=save, args=(n,)) for n in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    nums = [r["number"] for r in rows("select number from jurisdiction_settings where jurisdiction_id = :j order by number", j=w.id["a"])]
    check(sorted(results) == [200] * 6 and nums == list(range(1, 12)), f"six saves at the same moment all succeed and the numbers have no gaps ({nums})")
    w.admin.put("/settings", json={"content": v1})


# ---------- 4. logo ----------

def logo(w):
    print("logo")
    admin = w.admin
    base = admin.get("/settings").json()
    n = base["version"]["number"]
    check(admin.get("/settings/logo").status_code == 404, "no logo yet: 404")
    data = png()
    r = admin.post("/settings/logo", files={"file": ("mark.png", data, "image/png")})
    check(r.status_code == 200 and r.json()["version"]["number"] == n + 1 and r.json()["version"]["changed"] == ["branding"], "a PNG is accepted and saved as a new settings version (branding changed)")
    lg = r.json()["content"]["branding"]["logo"]
    check(lg["content_type"] == "image/png" and lg["size"] == len(data) and lg["width"] == 32 and lg["height"] == 32 and lg["name"] == "mark.png" and len(lg["sha256"]) == 64,
          "the logo entry: type, size, pixels, name, sha256")
    got = admin.get("/settings/logo")
    check(got.status_code == 200 and got.content == data and got.headers["content-type"] == "image/png" and got.headers["x-content-type-options"] == "nosniff", "the logo is served with its type and nosniff")
    check(storage.exists(f"logos/{w.id['a']}/{lg['sha256']}") and not storage.exists(f"logos/{w.id['b']}/{lg['sha256']}"), "it is stored under the county's own prefix")
    check(w.badmin.get("/settings/logo").status_code == 404, "county B has no logo (and does not see A's)")
    for role in ("review_lead", "reviewer", "outside_reviewer", "applicant"):
        c = w.u[role].client(w.slug["a"])
        check(c.get("/settings/logo").content == data, f"{role}: sees the logo")
    check(w.admin.get(f"/settings/logo?jurisdiction={w.slug['a']}").status_code == 200, "?jurisdiction= works for an image tag")
    acc = w.u["applicant"].client(w.slug["a"]).get("/me/access").json()["branding"]
    check(acc["display_name"] == "Test County Building Division" and acc["logo"] == lg["sha256"] and acc["primary_color"] == "#0f62fe", "/me/access gives every role the display name, colour and logo")
    check(admin.post("/settings/logo", files={"file": ("mark.png", data, "image/png")}).status_code == 409, "uploading the same logo again: 409 (no changes)")
    r = admin.post("/settings/logo", files={"file": ("photo.jpg", jpeg(), "image/jpeg")})
    check(r.status_code == 200 and r.json()["content"]["branding"]["logo"]["content_type"] == "image/jpeg" and admin.get("/settings/logo").headers["content-type"] == "image/jpeg", "a JPEG replaces it")
    # refusals
    refusals = {
        "SVG": (b'<svg xmlns="http://www.w3.org/2000/svg" onload="alert(1)"/>', "logo.svg", "image/svg+xml"),
        "text named .png": (b"not an image at all", "logo.png", "image/png"),
        "a GIF": (b"GIF89a" + b"\x00" * 40, "logo.gif", "image/gif"),
        "a PNG header with garbage after it": (b"\x89PNG\r\n\x1a\n" + b"\x00" * 100, "bad.png", "image/png"),
        "a PNG that is too small": (png(8), "tiny.png", "image/png"),
        "a PNG that is too big": (b"\x89PNG\r\n\x1a\n" + b"\x00" * (county_settings.LOGO_MAX_BYTES + 10), "big.png", "image/png"),
        "an empty file": (b"", "empty.png", "image/png"),
    }
    for name, (blob, filename, ctype) in refusals.items():
        r = admin.post("/settings/logo", files={"file": (filename, blob, ctype)})
        check(r.status_code == 422, f"refused: {name} (422)")
    check(admin.get("/settings").json()["version"]["number"] == n + 2, "no refused upload changed the settings")
    # a save cannot set a logo, can remove it
    cur = admin.get("/settings").json()
    forged = json.loads(json.dumps(cur["content"]))
    forged["branding"]["logo"] = {"sha256": "b" * 64, "content_type": "image/png", "size": 10}
    r = admin.put("/settings", json={"content": forged})
    check(r.status_code == 422 and r.json()["detail"]["errors"][0]["path"] == "branding/logo", "a save cannot point the logo at another object (422)")
    same = json.loads(json.dumps(cur["content"]))
    same["branding"]["display_name"] = "Test County Building Division, renamed"
    check(admin.put("/settings", json={"content": same}).json()["content"]["branding"]["logo"] == cur["content"]["branding"]["logo"], "a save that keeps the logo as it is keeps it")
    gone = json.loads(json.dumps(same))
    gone["branding"]["logo"] = None
    r = admin.put("/settings", json={"content": gone})
    check(r.status_code == 200 and r.json()["content"]["branding"]["logo"] is None and admin.get("/settings/logo").status_code == 404, "a save with logo null removes it")
    check(w.u["reviewer"].client(w.slug["a"]).post("/settings/logo", files={"file": ("m.png", data, "image/png")}).status_code == 403, "a reviewer cannot upload (403)")
    admin.put("/settings", json={"content": {**gone, "branding": {**gone["branding"], "display_name": "Test County Building Division"}}})


# ---------- 5. record numbers ----------

def numbering(w):
    print("record numbers")
    admin, a = w.admin, w.id["a"]
    cur = admin.get("/settings").json()["content"]
    cur["numbering"] = {"format": "{type}-{yyyy}-{seq:5}", "types": {"commercial_building": {"prefix": "BLD"}, "house": {"prefix": "RES"}}}
    r = admin.put("/settings", json={"content": cur})
    assert r.status_code == 200, r.text
    year = datetime.now(timezone.utc).year
    prev = admin.get("/settings/numbering/preview", params={"permit_type": "commercial_building"}).json()
    check(prev["number"] == f"BLD-{year}-00001" and prev["next"] == 1 and prev["prefix"] == "BLD", f"the preview shows the next number ({prev['number']})")
    check(admin.get("/settings/numbering/preview", params={"permit_type": "commercial_building"}).json()["number"] == prev["number"], "...and takes none")
    t = admin.get("/settings/numbering/preview", params={"permit_type": "house", "format": "{type}.{yy}-{seq:3}", "prefix": "HSE"}).json()
    check(t["number"] == f"HSE.{year % 100:02d}-001", "an unsaved format and prefix can be tried in the preview")
    check(admin.get("/settings/numbering/preview", params={"format": "{type}"}).status_code == 422 and admin.get("/settings/numbering/preview", params={"prefix": "bad"}).status_code == 422,
          "the preview refuses a bad format or prefix (422)")
    made = lambda name, key="commercial_building", client=admin: client.post("/projects", json={"name": name, "jurisdiction": "x", "permit_type": key})
    p1, p2 = made("n1"), made("n2")
    check(p1.status_code == 201 and p1.json()["record_number"] == f"BLD-{year}-00001" and p2.json()["record_number"] == f"BLD-{year}-00002", "the first two pinned applications: BLD-<year>-00001, 00002")
    check(admin.get(f"/projects/{p1.json()['id']}").json()["record_number"] == f"BLD-{year}-00001" and any(p["record_number"] == f"BLD-{year}-00002" for p in admin.get("/projects").json()),
          "the number is on the application and in the list")
    h = made("n3", "house")
    check(h.json()["record_number"] == f"RES-{year}-00001", "another permit type has its own prefix and its own counter (RES-<year>-00001)")
    check(admin.get(f"/projects/{p1.json()['id']}/activity").json()["items"][0]["payload"]["record_number"] == f"BLD-{year}-00001", "project.created names the record number")
    free = admin.post("/projects", json={"name": "n-free", "jurisdiction": "x", "permit_type": "something else"})
    check(free.json()["record_number"] is None and admin.get(f"/projects/{w.pid}").json()["record_number"] is None, "an application with no pinned permit type has no record number")
    check(admin.patch(f"/projects/{p1.json()['id']}", json={"record_number": "X-1"}).status_code == 422, "a client cannot set the record number (PATCH: unknown field)")
    check(made("n-inj", "commercial_building").json()["record_number"] == f"BLD-{year}-00003", "the counter went on (00003)")
    # the same stem shares a counter
    cur = admin.get("/settings").json()["content"]
    cur["numbering"]["types"]["house"] = {"prefix": "BLD"}
    admin.put("/settings", json={"content": cur})
    check(made("n4", "house").json()["record_number"] == f"BLD-{year}-00004", "two permit types that print the same stem share one counter: no repeated number")
    # a new format starts its own count; going back continues the old one
    cur["numbering"] = {"format": "{type}-{seq:3}", "types": {"commercial_building": {"prefix": "BLD"}, "house": {"prefix": "RES"}}}
    admin.put("/settings", json={"content": cur})
    check(made("n5").json()["record_number"] == "BLD-001", "a new format: its own counter, from 1 (a format with no year never restarts)")
    cur["numbering"]["format"] = "{type}-{yyyy}-{seq:5}"
    admin.put("/settings", json={"content": cur})
    check(made("n6").json()["record_number"] == f"BLD-{year}-00005", "back to the old format: its counter continues (00005)")
    # a new year restarts
    with use_jurisdiction(a), Session() as s:
        nx = county_settings.next_record_number(s, a, "commercial_building", on=date(year + 1, 1, 2))
        s.commit()
    check(nx == f"BLD-{year + 1}-00001", "the first number of next year is 00001")
    with use_jurisdiction(a), Session() as s:
        check(county_settings.next_record_number(s, a, "commercial_building", on=date(year + 1, 6, 1)) == f"BLD-{year + 1}-00002", "...then 00002")
        s.rollback()
        check(county_settings.next_record_number(s, a, "commercial_building", on=date(year + 1, 6, 1)) == f"BLD-{year + 1}-00002", "a rolled-back number is given again (no gap)")
        s.rollback()
    # a failed create gives its number back
    before = scalar("select last_value from record_counters where jurisdiction_id = :j and stem = :s", j=a, s=f"BLD-{year}-#")
    r = admin.post("/projects", json={"name": "n-bad", "jurisdiction": "x", "permit_type": "commercial_building", "answers": {"not_a_field": 1, "name": 5}})
    check(r.status_code == 422, "a create refused for its answers (422)")
    check(scalar("select last_value from record_counters where jurisdiction_id = :j and stem = :s", j=a, s=f"BLD-{year}-#") == before, "...did not use up a number")
    check(made("n7").json()["record_number"] == f"BLD-{year}-{before + 1:05d}", "the next create takes the number the failed one would have had")
    # the database refuses a repeat
    existing = scalar("select record_number from projects where jurisdiction_id = :j and name = 'n1'", j=a)
    def dup():
        with owner.begin() as c:
            c.execute(text("update projects set record_number = :n where jurisdiction_id = :j and name = 'n2'"), {"n": existing, "j": a})
    check(refused(dup, ["unique", "duplicate"]), "the database refuses a repeated record number in a county")
    bb = made("b1", "commercial_building", w.badmin)
    check(bb.json()["record_number"] == f"COM-{year % 100:02d}-0001", f"county B (no numbering saved): the default format {{type}}-{{yy}}-{{seq:4}} ({bb.json()['record_number']})")
    # parallel creates
    print("record numbers: parallel creates")
    want_before = scalar("select last_value from record_counters where jurisdiction_id = :j and stem = :s", j=a, s=f"BLD-{year}-#")
    out, errors = [], []
    clients = [w.u["county_admin"].client(w.slug["a"]) for _ in range(8)]

    def worker(i):
        try:
            for k in range(4):
                r = clients[i].post("/projects", json={"name": f"par-{i}-{k}", "jurisdiction": "x", "permit_type": "commercial_building"})
                out.append((r.status_code, r.json().get("record_number")))
        except Exception as e:      # pragma: no cover
            errors.append(repr(e))
    threads = [threading.Thread(target=worker, args=(i,)) for i in range(8)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    got = sorted(n for s, n in out if s == 201)
    expect = [f"BLD-{year}-{want_before + k:05d}" for k in range(1, 33)]
    check(not errors and len(out) == 32 and all(s == 201 for s, _ in out), f"32 applications created by 8 clients at the same time all succeeded ({errors[:1]})")
    check(len(set(got)) == 32 and got == expect, f"their record numbers are unique and gap-free ({got[0]} to {got[-1]})")
    # the same with direct transactions that hold the lock a while, and one that rolls back
    taken, lock = [], threading.Lock()

    def slow(i):
        with use_jurisdiction(a), Session() as s:
            n = county_settings.next_record_number(s, a, "house", on=date(2040, 1, 1))
            time.sleep(0.05)
            if i == 3:
                s.rollback()
                return
            s.commit()
            with lock:
                taken.append(n)
    with ThreadPoolExecutor(10) as pool:
        list(pool.map(slow, range(10)))
    nums = sorted(int(n.rsplit("-", 1)[1]) for n in taken)
    check(len(taken) == 9 and nums == list(range(1, 10)), f"ten transactions, one rolled back: the nine that committed hold 1..9 ({nums})")


# ---------- 6. due days ----------

def due_days(w):
    print("due days through the API")
    cur = w.admin.get("/settings").json()["content"]
    check(sc.due_date_for(cur, "commercial_building", "first_review", date(2026, 11, 20)) == date(2026, 12, 7), "the county's saved holidays are used (Thanksgiving skipped)")
    check(sc.due_date_for(cur, "commercial_building", "resubmittal", date(2026, 12, 21)) == date(2026, 12, 29), "5 business days from Mon 2026-12-21 skip Christmas Day (Fri) and the weekend")
    check(sc.due_date_for(cur, "house", "first_review", date(2026, 12, 20)) == date(2027, 1, 4), "a house's own rule: 15 calendar days")
    none = json.loads(json.dumps(cur))
    none.pop("due_days")
    check(sc.due_date_for(none, "house", "first_review", date(2026, 12, 20)) is None, "a county with no due days gets None")


# ---------- 7. email ----------

def email(w):
    print("email")
    admin, a = w.admin, w.id["a"]
    cur = admin.get("/settings").json()["content"]
    check(cur["emails"]["invite"]["subject"] == "{county}: your invitation", "the county's wording is saved")
    r = admin.put("/settings", json={"content": {**cur, "emails": {"invite": {"subject": "{county}: your invitation", "intro": "Welcome to {county}. {inviter} added you as {role}. <i>Link: {link}</i>"}}}})
    check(r.status_code == 422, "an intro with a placeholder the template does not offer ({link}): 422")
    # patched settings need base; the county in test A has the intro from good()
    invitee = f"inv-{uuid.uuid4().hex[:8]}@authkit.invalid"
    r = admin.post("/members/invitations", json={"email": invitee, "role": "reviewer"})
    check(r.status_code == 201, "an invitation is created")
    out = rows("select id, payload from outbox where jurisdiction_id = :j and payload->>'to' = :e", j=a, e=invitee)
    check(len(out) == 1 and out[0]["payload"]["override"] == good()["emails"]["invite"], "the mail carries the county's override of subject and intro")
    w.mail_ids = [o["id"] for o in out]
    # nothing sent yet or sent: render the payload the worker sees
    payload = {**out[0]["payload"], "context": {"county": "Settings A", "inviter": "Name county_admin", "role": "reviewer", "days": 7, "link": "https://x.invalid/t", "outside": False, "ends": None}}
    subject, body, html = mailer.render(payload["template"], payload["context"], payload["override"])
    check(subject == "Settings A: your invitation" and body.startswith("Hello,\n\nWelcome to Settings A. Name county_admin added you as reviewer.\n\nName county_admin invited you"),
          "subject and intro in the mail as the county wrote them, placeholders filled")
    check("<p>Welcome to Settings A. Name county_admin added you as reviewer.</p>" in html, "...also in the HTML mail")
    # another county and another template are untouched
    other = f"inv-{uuid.uuid4().hex[:8]}@authkit.invalid"
    r = w.badmin.post("/members/invitations", json={"email": other, "role": "reviewer"})
    ob = rows("select id, payload from outbox where payload->>'to' = :e", e=other)
    w.mail_ids += [o["id"] for o in ob]
    check(r.status_code == 201 and "override" not in ob[0]["payload"], "county B has no override: its mail is the plain template")
    from app import outbox
    with use_jurisdiction(a), Session() as s:
        row = outbox.add(s, "email", {"to": "x@authkit.invalid", "template": "password_reset", "context": {}})
        check("override" not in row.payload, "a template that cannot be reworded never carries an override")
        row = outbox.add(s, "email", {"to": "x@authkit.invalid", "template": "invite", "context": {}})
        check(row.payload["override"]["subject"] == "{county}: your invitation", "outbox.add copies the county's override for a template that can be reworded")
        s.rollback()
    with Session() as s:
        row = outbox.add(s, "email", {"to": "x@authkit.invalid", "template": "invite", "context": {}})
        check("override" not in row.payload, "outside a county (no jurisdiction set) there is no override")
        s.rollback()
    # saving again changes only mails made afterwards: the override is copied into the row
    cur = admin.get("/settings").json()["content"]
    cur["emails"] = {}
    admin.put("/settings", json={"content": cur})
    check(rows("select payload from outbox where id = :i", i=w.mail_ids[0])[0]["payload"]["override"]["subject"] == "{county}: your invitation", "a queued mail keeps the wording it was made with")
    again = f"inv-{uuid.uuid4().hex[:8]}@authkit.invalid"
    admin.post("/members/invitations", json={"email": again, "role": "reviewer"})
    o2 = rows("select id, payload from outbox where payload->>'to' = :e", e=again)
    w.mail_ids += [o["id"] for o in o2]
    check("override" not in o2[0]["payload"], "after the wording was removed, new mails are plain")
    cur["emails"] = good()["emails"]
    admin.put("/settings", json={"content": cur})


# ---------- 8. roles ----------

def roles(w):
    print("roles")
    cur = w.admin.get("/settings").json()
    content = cur["content"]
    body = {"content": {**content, "branding": {**content["branding"], "display_name": "Changed by someone"}}}
    for role in ("review_lead", "reviewer"):
        c = w.u[role].client(w.slug["a"])
        reads = [c.get("/settings"), c.get("/settings/history"), c.get("/settings/versions/1"), c.get("/settings/adopted"), c.get("/settings/numbering/preview")]
        check([r.status_code for r in reads] == [200] * 5, f"{role}: reads settings, history, versions, adopted editions and the preview")
        writes = [c.put("/settings", json=body), c.post("/settings/logo", files={"file": ("m.png", png(), "image/png")})]
        check([r.status_code for r in writes] == [403, 403], f"{role}: cannot write (403)")
    for role in ("outside_reviewer", "applicant"):
        c = w.u[role].client(w.slug["a"])
        codes = [c.get("/settings").status_code, c.get("/settings/history").status_code, c.get("/settings/adopted").status_code, c.put("/settings", json=body).status_code]
        check(codes == [403] * 4, f"{role}: 403 on settings ({codes}), though it sees the branding in /me/access")
    stranger = w.u["stranger"].client(w.slug["a"])
    check(stranger.get("/settings").status_code == 404 and stranger.put("/settings", json=body).status_code == 404 and stranger.get("/settings/logo").status_code == 404, "no membership: 404")
    check(TestClient(app, headers={"X-Jurisdiction": w.slug["a"]}).get("/settings").status_code == 401, "no session: 401")
    check(w.badmin.get("/settings").json()["content"]["branding"]["display_name"] == "B County", "another county's admin sees its own settings, not A's")
    me = w.u["reviewer"].client(w.slug["a"]).get("/me/access").json()["actions"]
    check("settings.read" in me and "settings.manage" not in me and "settings.manage" in w.admin.get("/me/access").json()["actions"], "/me/access: reviewer has settings.read; only the admin has settings.manage")
    # a root under a grant: read only
    root = w.u["root"].client(w.slug["a"])
    check(root.get("/settings").status_code == 404, "a root without a grant: 404 (as a stranger)")
    with owner.begin() as c:
        c.execute(text("insert into support_grants (id, jurisdiction_id, grantee_user_id, granted_by, reason, ends_at) values (gen_random_uuid()::text, :j, :u, :a, 'settings test', now() + interval '3 hours')"),
                  {"j": w.id["a"], "u": w.u["root"].id, "a": w.u["county_admin"].id})
    check(root.get("/settings").status_code == 200 and root.get("/settings/history").status_code == 200, "a root under a grant reads the settings")
    before = len(activity_rows(w.id["a"]))
    check([root.put("/settings", json=body).status_code, root.post("/settings/logo", files={"file": ("m.png", png(), "image/png")}).status_code] == [403, 403], "...and cannot write (403)")
    check(len(activity_rows(w.id["a"])) == before and w.admin.get("/settings").json()["version"]["number"] == cur["version"]["number"], "...so nothing changed")
    check(scalar("select count(*) from activity where jurisdiction_id = :j and event = 'support.accessed'", j=w.id["a"]) >= 4, "every request under the grant is logged as support.accessed")
    with owner.begin() as c:
        c.execute(text("delete from support_grants where jurisdiction_id = :j"), {"j": w.id["a"]})


# ---------- 9. platform root ----------

def platform(w):
    print("platform root: any county, always")
    c = w.id["c"]
    base = f"/platform/counties/{c}"
    root = w.u["root"].client(w.slug["a"])
    r = root.get(f"{base}/settings")
    check(r.status_code == 200 and r.json()["version"] is None and r.json()["content"] == {}, "county C has no admin and no settings: the root reads empty settings")
    content = {"branding": {"display_name": "County C"}, "codes": [{"code": "IBC", "edition": "2021", "effective_from": "2022-01-01"}], "numbering": {"format": "C-{seq:3}"}}
    r = root.put(f"{base}/settings", json={"content": content, "base_version": 0})
    check(r.status_code == 200 and r.json()["version"]["number"] == 1 and r.json()["version"]["actor_kind"] == "platform" and r.json()["version"]["created_by"] == "Name root",
          "the root saves county C's settings (no admin there): version 1, actor platform")
    check(root.put(f"{base}/settings", json={"content": content}).status_code == 409, "...with the same refusals (identical: 409)")
    bad = {**content, "numbering": {"format": "nope"}}
    check(root.put(f"{base}/settings", json={"content": bad}).status_code == 422, "...and the same validation (422)")
    check(root.get(f"{base}/settings/adopted", params={"date": "2023-01-01"}).json()["codes"][0]["edition"] == "2021" and root.get(f"{base}/settings/history").json()[0]["actor_kind"] == "platform"
          and root.get(f"{base}/settings/versions/1").status_code == 200 and root.get(f"{base}/settings/numbering/preview", params={"format": "C-{seq:3}"}).json()["number"] == "C-001",
          "...reads adopted editions, history, a version and the preview")
    r = root.post(f"{base}/settings/logo", files={"file": ("c.png", png(24), "image/png")})
    check(r.status_code == 200 and root.get(f"{base}/settings/logo").status_code == 200, "...uploads a logo and reads it")
    rows_c = activity_rows(c)
    check([r["event"] for r in rows_c] == ["settings.saved", "settings.saved"] and all(r["actor_kind"] == "platform" and r["actor_user_id"] == w.u["root"].id for r in rows_c),
          "county C's activity shows both saves as actor_kind platform with the root's id")
    pe = rows("select event, target, payload from platform_events where actor_user_id = :u and target = :t and event = 'settings.saved'", u=w.u["root"].id, t=f"jurisdiction:{c}")
    check(len(pe) == 2 and pe[0]["payload"]["version"] in (1, 2), "the platform audit log has the same two events")
    check(root.get("/platform/counties/00000000-0000-0000-0000-000000000000/settings").status_code == 404, "an unknown county: 404")
    check(w.admin.get(f"{base}/settings").status_code == 404 and w.admin.put(f"{base}/settings", json={"content": content}).status_code == 404, "a county admin (not a root): 404 on the platform routes")
    cold = w.u["root"].client(w.slug["a"], verified=False)
    check(cold.get(f"{base}/settings").status_code == 403 and cold.put(f"{base}/settings", json={"content": bad}).status_code == 403, "a root that has not passed the second factor: 403")
    # with an admin present the root may still write
    authkit.add_membership(owner, w.u["stranger"], c, "county_admin")
    r = root.put(f"{base}/settings", json={"content": {**content, "branding": {"display_name": "County C, edited by the platform"}}})
    check(r.status_code == 200 and r.json()["version"]["number"] == 3, "county C now has an admin: the root still saves (version 3)")
    admin_c = w.u["stranger"].client(w.slug["c"])
    check(admin_c.get("/settings").json()["content"]["branding"]["display_name"] == "County C, edited by the platform" and admin_c.get("/settings/history").json()[0]["actor_kind"] == "platform",
          "the county's admin sees the root's change in the history, marked platform")
    check(root.get("/projects").status_code == 404, "settings are not application data: the root still sees no application without a grant")


# ---------- 10. agents ----------

def agents(w):
    print("agents: adopted codes on the application")
    a = w.id["a"]
    admin = w.admin
    cur = admin.get("/settings").json()["content"]
    check(len(cur["codes"]) == 3, "county A's codes are the saved ones (CBC 2019 to 2022-12-31, CBC 2022 from 2023-01-01, IRC 2021)")
    pid = admin.post("/projects", json={"name": "ctx-old", "jurisdiction": "x", "permit_type": "commercial_building"}).json()["id"]
    new_pid = admin.post("/projects", json={"name": "ctx-new", "jurisdiction": "x", "permit_type": "commercial_building"}).json()["id"]
    with owner.begin() as c:
        c.execute(text("update projects set created_at = '2022-06-01 12:00+00', code_editions = null where id = :p  -- T8.1 fixes the editions when an application is made: backdating it means clearing them"), {"p": pid})
        c.execute(text("update projects set created_at = '2023-01-01 00:00+00', code_editions = null where id = :p"), {"p": new_pid})
    with use_jurisdiction(a), Session() as s:
        vid = s.query(Version).filter_by(project_id=pid).one().id
        nid = s.query(Version).filter_by(project_id=new_pid).one().id
        old, new = Context(s, vid), Context(s, nid)
        check(old.application["adopted_codes"]["CBC"]["edition"] == "2019" and new.application["adopted_codes"]["CBC"]["edition"] == "2022",
              "ctx.application['adopted_codes']: the edition in force on the day the application was created (2022-06-01: CBC 2019; 2023-01-01: CBC 2022)")
        check(old.application["adopted_codes"]["CBC"]["amendments_note"].startswith("Local amendments") and "IRC" in old.application["adopted_codes"] and "created_at" not in old.application,
              "the entry carries its amendments; created_at is still not in the application dict")
        check(old.code("CBC", section="1613.2.5")["edition"] == "2019" and new.code("CBC", section="1613.2.5")["edition"] == "2022",
              "ctx.code(code, section=...) uses the adopted edition")
        check(old.code("CBC", "2022", "1613.2.5")["edition"] == "2022" and old.code("CBC", "2019", "1613.2.5")["edition"] == "2019", "an explicit edition is still honoured (positional)")
        check(old.code("IBC", section="1613.2.5") is None and old.code("CBC", section="9999.9") is None, "no adopted edition of that code, or no such section: None")
        check([e["section"] for e in old.code_search("CBC", prefix="1613")][:2] == ["1613.1", "1613.2"] and old.code_search("CBC", prefix="1613") == old.code_search("CBC", "2019", "1613")
              and old.code_search("IBC") == [], "ctx.code_search without an edition uses the adopted one; [] when none")
        try:
            old.code("CBC")
            raised = False
        except TypeError:
            raised = True
        check(raised, "ctx.code needs a section")
    # B has no adopted codes
    b_pid = w.badmin.post("/projects", json={"name": "ctx-b", "jurisdiction": "x", "permit_type": "commercial_building"}).json()["id"]
    with use_jurisdiction(w.id["b"]), Session() as s:
        ctx = Context(s, s.query(Version).filter_by(project_id=b_pid).one().id)
        check(ctx.application["adopted_codes"] == {} and ctx.code("CBC", section="1613.2.5") is None, "a county that adopted nothing: adopted_codes is empty and ctx.code without an edition is None")


# ---------- clean-up ----------

def cleanup(w):
    authkit.remove_users(owner)
    if w is None:
        return
    for k, j in w.id.items():
        try:
            storage.delete_prefix(f"logos/{j}/")
        except Exception:
            pass
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_config', 'on', true)"))
        c.execute(text("select set_config('app.purge_settings', 'on', true)"))
        for j in w.id.values():
            authkit.purge_activity(c, "jurisdiction_id = :j", j=j)
            c.execute(text("delete from outbox where jurisdiction_id = :j"), {"j": j})
            for t in ("support_grants", "invitations", "memberships"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update projects set permit_type_id = null, config_version_id = null where jurisdiction_id = :j"), {"j": j})
            c.execute(text("update permit_types set current_version_id = null where jurisdiction_id = :j"), {"j": j})
            for t in ("jobs", "files", "versions", "projects", "config_versions", "permit_types", "record_counters", "jurisdiction_settings"):
                c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": j})
            c.execute(text("delete from jurisdictions where id = :j"), {"j": j})
        c.execute(text("select set_config('app.purge_platform_events', 'on', true)"))
        c.execute(text("delete from platform_events where target like 'jurisdiction:%' and target = any(:t)"), {"t": [f"jurisdiction:{j}" for j in w.id.values()]})
    for mail_id in getattr(w, "mail_ids", []):
        (config.MAIL_DIR / f"{mail_id}.eml").unlink(missing_ok=True)


def main():
    content()
    w = None
    try:
        w = build(uuid.uuid4().hex[:6])
        database(w)
        flow(w)
        logo(w)
        numbering(w)
        due_days(w)
        email(w)
        roles(w)
        platform(w)
        agents(w)
    finally:
        cleanup(w)
    left = scalar("select count(*) from jurisdictions where slug like 'set-%'") + scalar("select count(*) from users where email like '%@authkit.invalid'")
    left += scalar("select count(*) from jurisdiction_settings where jurisdiction_id not in (select id from jurisdictions)") + scalar("select count(*) from record_counters where jurisdiction_id not in (select id from jurisdictions)")
    check(left == 0, "cleanup: the test counties, settings, counters and users are gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
