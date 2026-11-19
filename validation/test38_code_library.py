"""T2.6 checks: the code library (`code_sections`, `config/code_library/*.yaml`, `scripts/load_code_library.py`, `ctx.code`, `/code-library`).
No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/scripts:/code/scripts" api python /code/validation/test38_code_library.py

Runs inside the api container (the app through TestClient; the database owner `fyp` for set-up and clean-up). Creates one throwaway
county with one user per role and removes everything at the end. The loaded library is only READ, except one section the test adds
and removes again, and one it changes and the loader puts back. Decision P11: no code text, so the rules are length, a source note and
no long quotation (there is no code text to compare with).
1. Seed files: all valid; the sections each code and edition must hold (what the planned agents read); edition differences are right
   (IBC 2015 numbering behind CBC 2016, ASCE 7-10 vs 7-16); related refs resolve; fact topics exist; key values are plain data.
2. Rules: the schema and the checks refuse a missing source note, a summary over 400 characters, an unknown code or edition, a quotation of
   8 words or more (7 words is allowed), a repeated section, a related ref to nothing, an unknown fact topic.
3. Table and loader: no tenant column or row security; the app role can SELECT but not write; the loader run twice changes nothing the second
   time; a changed row is put back; an invalid file writes nothing; a section removed from a file is reported as stale and kept.
4. Context: `ctx.code` gives the entry or None (no exception), `ctx.code_search` a chapter in section order; edition helpers.
5. API: any role but an applicant reads; applicant 403, no role 404, no session 401; search by code, edition, prefix and text (wildcards are
   literal); one section by number (also one with a space); the editions list; nothing writes.
"""
import copy
import importlib.util
import io
import contextlib
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402

import authkit  # noqa: E402
from app import codelib, config  # noqa: E402
from app.context import Context  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.main import app  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []

# What the planned agents read (docs/AGENTS.md section 5: code_structural, code_residential, house_foundation) and the sections the
# sample drawings and reports cite. Every edition of the code must hold these.
NEEDED = {
    "IBC": ["1603.1.5", "1603.1.6", "1604.5", "1609.3", "1609.4", "1613.2.1", "1613.2.2", "1613.2.4", "1613.2.5", "1704.3", "1705.6", "1705.12", "1803.2", "1803.5.3", "1803.5.11",
            "1803.5.12", "1803.6", "1806.2", "1808.6", "1809.7", "1810.1"],
    "CBC": ["1603.1.5", "1613.2.5", "1704.3", "1705.6", "1803.6", "1809.7"],
    "ASCE7": ["1.5.1", "Table 1.5-2", "11.4.1", "11.4.3", "11.4.4", "11.6", "11.8.2", "12.8.1.1", "20.1", "26.5.1", "26.7"],
    "IRC": ["R301.2", "R301.2.2.1", "R401.4", "R401.4.1", "R403.1.1", "R403.1.8", "R506.1"],
}
SIZES = {("IBC", "2018"): 97, ("IBC", "2021"): 97, ("CBC", "2016"): 96, ("CBC", "2019"): 97, ("CBC", "2022"): 97, ("ASCE7", "7-10"): 35, ("ASCE7", "7-16"): 37,
         ("IRC", "2018"): 26, ("IRC", "2021"): 26}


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


def problems_of(doc):
    return codelib.check(doc)


def has(problems, *words):
    return any(all(w in p for w in words) for p in problems)


# ---------- 1. the seed files ----------

def seed_files():
    print("seed files")
    docs = codelib.load_all()
    check(codelib.check_all() == [], "every seed file is valid (schema, rules, references, fact topics)")
    check({k: len(d["sections"]) for k, d in docs.items()} == SIZES, f"sections per code and edition: {SIZES}")
    for (code, edition), doc in docs.items():
        have = {s["section"] for s in doc["sections"]}
        want = [{"1613.2.5": "1613.3.5"}.get(w, w) if (code, edition) == ("CBC", "2016") else w for w in NEEDED[code]]   # IBC 2015 numbering
        missing = [w for w in want if w not in have]
        check(not missing, f"{code} {edition} holds the sections the agents read ({len(want)}); missing {missing}")
        check(all(len(s["summary"]) <= 400 and len(s["title"]) <= 200 for s in doc["sections"]), f"{code} {edition}: every summary is at most 400 characters")
        check(doc["source_note"] and all((s.get("source_note") or doc["source_note"]) for s in doc["sections"]), f"{code} {edition}: every section has a source note")
        check(all("not code text" in (s.get("source_note") or doc["source_note"]) for s in doc["sections"]), f"{code} {edition}: every source note says it is not code text")
        check(len({s["summary"] for s in doc["sections"]}) > len(doc["sections"]) * 0.95, f"{code} {edition}: summaries are written one by one")

    def sec(code, edition, number):
        return next((s for s in docs[(code, edition)]["sections"] if s["section"] == number), None)

    # edition differences
    check(sec("CBC", "2016", "1613.3.5") and not sec("CBC", "2016", "1613.2.5"), "CBC 2016 (IBC 2015 numbering): seismic design category is 1613.3.5")
    check(sec("CBC", "2019", "1613.2.5") and not sec("CBC", "2019", "1613.3.5"), "CBC 2019 (IBC 2018 numbering): it is 1613.2.5")
    check(sec("IBC", "2018", "1705.12")["title"].startswith("Special inspections for seismic") and sec("CBC", "2016", "1705.11")["title"].startswith("Special inspections for seismic"),
          "special inspections for seismic resistance: 1705.12 in IBC 2018, 1705.11 in the 2015 numbering")
    check(sec("CBC", "2016", "1705.10")["title"].startswith("Special inspections for wind") and sec("IBC", "2018", "1705.10")["title"].startswith("Structural integrity"),
          "1705.10 is wind in the 2015 numbering and deep foundation integrity from 2018")
    check(sec("ASCE7", "7-10", "11.4.7")["title"].startswith("Site-specific") and sec("ASCE7", "7-16", "11.4.8")["title"].startswith("Site-specific")
          and sec("ASCE7", "7-16", "11.4.7")["title"].startswith("MCEG") and not sec("ASCE7", "7-10", "26.9"), "ASCE 7-10 vs 7-16: 11.4.7, 11.4.8 and 26.9 differ")
    check(sec("CBC", "2019", "1613.2.5")["related"][0] == "IBC 2018 1613.2.5" and sec("CBC", "2016", "1613.3.5")["related"][0] == "IBC 2015 1613.3.5",
          "a CBC entry's first related ref is the IBC section it is based on")
    check("ASCE7 7-10 11.6" in sec("CBC", "2016", "1613.3.5")["related"] and "ASCE7 7-16 11.6" in sec("IBC", "2021", "1613.2.5")["related"],
          "related refs point to the ASCE 7 edition each code adopts")
    # key values are the facts agents compare
    kv = sec("IBC", "2021", "1613.2.5")["key_values"]
    check(kv["sds_limits_g"] == [0.167, 0.33, 0.5] and kv["sd1_limits_g"] == [0.067, 0.133, 0.2] and kv["more_severe_governs"], "IBC 1613.2.5: the SDC thresholds as numbers")
    check(sec("ASCE7", "7-16", "Table 1.5-2")["key_values"]["seismic_Ie"] == {"I": 1.0, "II": 1.0, "III": 1.25, "IV": 1.5}, "ASCE 7 Table 1.5-2: seismic importance factors")
    check(sec("IBC", "2021", "1803.5.3")["key_values"]["expansion_index_above"] == 20, "IBC 1803.5.3: expansion index threshold 20")
    check(sec("IBC", "2021", "1806.2")["key_values"]["vertical_foundation_pressure_psf"]["crystalline bedrock"] == 12000, "IBC 1806.2: presumptive bearing values")
    # topics tie sections to the extracted facts
    topics = codelib.fact_topics()
    used = {t for d in docs.values() for s in d["sections"] for t in (s.get("key_values") or {}).get("fact_topics", [])}
    check(topics and used <= topics and {"sds", "sd1", "site_class", "seismic_design_category", "allowable_bearing", "expansion_index", "wind_speed"} <= used,
          f"{len(used)} fact topics are linked to sections and all exist in fact_topics.yaml")
    # P11: nothing that looks like quoted code text or a long sentence-by-sentence copy
    check(all(not codelib.long_quotes(d) for d in docs.values()), "no quotation of 8 words or more anywhere in the seed files")
    check(not any(" shall " in " " + s["summary"].lower() + " " for d in docs.values() for s in d["sections"]), "no summary uses the code's own 'shall' voice")
    return docs


# ---------- 2. the rules ----------

def rules(docs):
    print("rules")
    base = copy.deepcopy(docs[("IBC", "2021")])
    check(problems_of(base) == [], "the starting file is valid")

    def broken(change):
        doc = copy.deepcopy(base)
        change(doc)
        return problems_of(doc)

    def drop(d):
        del d["source_note"]
    check(has(broken(drop), "source_note"), "no source note: refused")
    def drop_sec(d):
        d["sections"][0]["summary"] = "x" * 401
    check(has(broken(drop_sec), "summary"), "a summary of 401 characters: refused")
    def exact(d):
        d["sections"][0]["summary"] = "y" * 400
    check(broken(exact) == [], "a summary of exactly 400 characters: accepted")
    def empty(d):
        d["sections"][0]["summary"] = ""
    check(has(broken(empty), "summary"), "an empty summary: refused")
    def code(d):
        d["code"] = "NFPA"
    check(has(broken(code), "code"), "an unknown code: refused")
    def edition(d):
        d["edition"] = "2099"
    check(has(broken(edition), "not in editions.yaml"), "an edition not in editions.yaml: refused")
    def edition_fmt(d):
        d["edition"] = "twenty"
    check(has(broken(edition_fmt), "edition"), "an edition in the wrong form: refused")
    def extra(d):
        d["sections"][0]["body"] = "the code text itself"
    check(has(broken(extra), "body") or has(broken(extra), "Additional"), "a field of the schema's list only: a `body` field is refused")
    nine = 'The section says "one two three four five six seven eight nine" and goes on.'
    def quote(d):
        d["sections"][0]["summary"] = nine
    check(has(broken(quote), "quotation of 9 words"), "a quotation of 9 words in a summary: refused")
    def quote_kv(d):
        d["sections"][0]["key_values"] = {"note": 'a “one two three four five six seven eight” b'}
    check(has(broken(quote_kv), "key_values", "quotation"), "a quotation of 8 words (curly quotes) in key values: refused")
    def short_quote(d):
        d["sections"][0]["summary"] = 'It calls this "ground snow load" and gives a table of "one two three four five six seven".'
    check(broken(short_quote) == [], "short quoted terms and a quotation of 7 words: accepted")
    def dup(d):
        d["sections"].append(copy.deepcopy(d["sections"][3]))
    check(has(broken(dup), "listed twice"), "a section listed twice: refused")
    def ghost(d):
        d["sections"][0]["related"] = ["IBC 2018 9999.9"]
    known = {k: {s["section"] for s in v["sections"]} for k, v in docs.items()}
    doc = copy.deepcopy(base)
    doc["sections"][0]["related"] = ["IBC 2018 9999.9"]
    check(has(codelib.check(doc, known), "not a section of the library"), "a related ref to a section that is not in the library: refused")
    doc["sections"][0]["related"] = ["IBC 2015 1603.1"]
    check(codelib.check(doc, known) == [], "a related ref into an edition listed as not seeded (IBC 2015): accepted")
    def badref(d):
        d["sections"][0]["related"] = ["see the code"]
    check(has(broken(badref), "related"), "a related ref that is not 'CODE edition section': refused")
    def topic(d):
        d["sections"][0]["key_values"] = {"fact_topics": ["no_such_topic"]}
    check(has(broken(topic), "fact topic"), "an unknown fact topic: refused")
    # a different 'file' of the loader with a broken file does not get far
    try:
        with owner.begin() as c:
            codelib.upsert(c, broken_doc(base))
        check(False, "upsert of an invalid file raises")
    except ValueError:
        check(True, "upsert of an invalid file raises ValueError")


def broken_doc(base):
    doc = copy.deepcopy(base)
    doc["sections"][0]["summary"] = "x" * 500
    doc["sections"].append({"section": "9999.1", "title": "Written by the broken file", "summary": "This section must never reach the table."})
    return doc


# ---------- 3. table and loader ----------

def loader(docs):
    print("table and loader")
    check(scalar("select count(*) from information_schema.columns where table_name='code_sections' and column_name='jurisdiction_id'") == 0,
          "code_sections has no jurisdiction_id")
    check(scalar("select relrowsecurity from pg_class where relname = 'code_sections'") is False, "code_sections has no row-level security (global reference data)")
    check(scalar("select has_table_privilege('fyp_app','code_sections','SELECT')"), "the app role can SELECT code_sections")
    check(not any(scalar(f"select has_table_privilege('fyp_app','code_sections','{p}')") for p in ("INSERT", "UPDATE", "DELETE", "TRUNCATE")),
          "the app role cannot INSERT, UPDATE, DELETE or TRUNCATE it")
    app_engine = create_engine(config.DATABASE_URL)
    try:
        with app_engine.begin() as c:
            c.execute(text("update code_sections set title = 'x'"))
        check(False, "the app role's UPDATE is refused")
    except DBAPIError as e:
        check("permission denied" in str(e), "the app role's UPDATE is refused (permission denied)")
    app_engine.dispose()
    check(scalar("select count(*) from code_sections where code = 'IBC' and edition = '2021' and section = '9999.1'") == 0, "the invalid file wrote nothing")
    check(scalar("select count(*) from code_sections where length(summary) > 400") == 0, "no stored summary is longer than 400 characters")

    spec = importlib.util.spec_from_file_location("load_code_library", REPO / "scripts" / "load_code_library.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    def run(*argv):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = mod.main(list(argv))
        return code, out.getvalue()

    total = sum(SIZES.values())
    code, out = run()
    check(code == 0 and f"{total} unchanged" in out, f"loading again: 0 inserted, 0 updated, {total} unchanged")
    check(scalar("select count(*) from code_sections") == total, f"the table holds {total} sections, one per seed entry")
    code, out = run()
    check(code == 0 and "0 inserted, 0 updated" in out.splitlines()[-1], "a third run changes nothing either")
    check(rows("select count(*) n from (select code, edition, section from code_sections group by 1,2,3 having count(*) > 1) d")[0]["n"] == 0, "no section is stored twice")
    code, out = run("--check")
    check(code == 0 and "9 files valid" in out, "--check validates without a database")
    code, out = run("ibc-2021")
    check(code == 0 and "IBC 2021" in out and "CBC" not in out, "one file can be loaded by name")
    check(run("nosuch")[0] == 2, "an unknown file name is refused")

    # a changed row is put back; a row only in the table is stale and kept
    with owner.begin() as c:
        c.execute(text("update code_sections set summary = 'changed by the test', key_values = '{}' where code='IBC' and edition='2021' and section='1613.2.5'"))
        c.execute(text("insert into code_sections (id, code, edition, section, title, summary, key_values, related, source_note) "
                       "values (:i, 'IBC', '2021', '9999.9', 'Extra', 'Only in the table.', '{}', '[]', 'test row; not code text')"), {"i": str(uuid.uuid4())})
    code, out = run("ibc-2021")
    check("1 updated" in out and "1 stale" in out, f"a changed row is updated and an extra row is reported stale: {out.strip()}")
    check(scalar("select summary from code_sections where code='IBC' and edition='2021' and section='1613.2.5'") == next(
        s["summary"] for s in docs[("IBC", "2021")]["sections"] if s["section"] == "1613.2.5"), "the changed row is back to the seed's text")
    check(scalar("select count(*) from code_sections where section = '9999.9'") == 1, "the stale row is kept (never deleted by the loader)")
    with owner.begin() as c:
        c.execute(text("delete from code_sections where section = '9999.9'"))
    check("0 stale" in run("ibc-2021")[1], "after removing it the loader reports no stale rows")


# ---------- 4. context and edition helpers ----------

def context():
    print("context")
    demo = scalar("select id from jurisdictions where slug = 'demo'")
    version = rows("select v.id from versions v join projects p on p.id = v.project_id where p.jurisdiction_id = :j order by v.created_at limit 1", j=demo)[0]["id"]
    with use_jurisdiction(demo), Session() as s:
        ctx = Context(s, version)
        e = ctx.code("IBC", "2021", "1613.2.5")
        check(e and e["title"] == "Seismic design category" and e["key_values"]["more_severe_governs"] is True and e["code"] == "IBC" and e["edition"] == "2021",
              "ctx.code returns the entry as a plain dict")
        check(set(e) == {"code", "edition", "section", "title", "summary", "key_values", "related", "source_note"}, "the entry has the library's columns and nothing else")
        check(ctx.code("IBC", "2021", "9999.9") is None and ctx.code("NFPA", "2021", "1") is None and ctx.code("IBC", "1999", "1613.2.5") is None,
              "an unknown section, code or edition gives None, not an error")
        check(ctx.code("ASCE7", "7-16", "Table 1.5-2")["section"] == "Table 1.5-2", "a section number with a space is found")
        chapter = ctx.code_search("IBC", "2021", "1613")
        secs = [x["section"] for x in chapter]
        check(secs[0] == "1613.1" and "1613.2.5" in secs and "1613.2.5.1" in secs and all(x.startswith("1613") for x in secs), f"code_search by prefix: {secs}")
        check(secs == sorted(secs, key=codelib._number_key), "code_search is in section-number order")
        all_1705 = [x["section"] for x in ctx.code_search("IBC", "2021", "1705")]
        check(all_1705.index("1705.9") < all_1705.index("1705.10") < all_1705.index("1705.12") < all_1705.index("1705.13"), "1705.9 comes before 1705.10 (numeric order)")
        check(len(ctx.code_search("IRC", "2021")) == SIZES[("IRC", "2021")] and ctx.code_search("IRC", "2021", "R403")[0]["section"] == "R403.1", "no prefix: the whole edition; IRC R403 sections")
        check(ctx.code_search("IBC", "2021", "77") == [], "a prefix with nothing under it gives an empty list")
        check(ctx.code("CBC", "2019", "1613.2.5")["related"][0] == "IBC 2018 1613.2.5", "CBC 2019 points to the IBC 2018 section it is based on")
        fallback = codelib.entry_for(s, "CBC", "2016", "1705.10")
        check(fallback and fallback["title"].startswith("Special inspections for wind"), "entry_for finds the CBC 2016 section itself")
        check(codelib.entry_for(s, "CBC", "2019", "9999") is None and codelib.entry_for(s, "IBC", "2021", "9999") is None, "entry_for gives None when neither the code nor its base has it")
    stated = {"2016 CBC": ("CBC", "2016"), "2019 CALIFORNIA BUILDING CODE (CBC)": ("CBC", "2019"), "2016 California Building Code (CBC)": ("CBC", "2016"),
              "CBC 2022": ("CBC", "2022"), "2018 International Building Code": ("IBC", "2018"), "2021 IBC": ("IBC", "2021"), "2021 IRC": ("IRC", "2021"),
              "ASCE 7-10": ("ASCE7", "7-10"), "ASCE/SEI 7-16": ("ASCE7", "7-16"), "2016 CBC, ASCE 7-10": ("CBC", "2016"),
              "LATEST EDITION OF THE CALIFORNIA BUILDING CODE": None, "2016 CBC and 2018 IBC": None, "2013 CBC / 2016 CBC": None, "": None, None: None,
              "ASCE 7": None, "IBC": None, "the building code 2019": None}
    got = {k: codelib.parse_edition(k) for k in stated}
    check(got == stated, f"parse_edition reads how drawings name a code; wrong: { {k: v for k, v in got.items() if v != stated[k]} }")
    check(codelib.adopted_asce7("CBC", "2016") == "7-10" and codelib.adopted_asce7("CBC", "2019") == "7-16" and codelib.adopted_asce7("IBC", "2021") == "7-16"
          and codelib.adopted_asce7("IRC", "2018") == "7-16" and codelib.adopted_asce7("IBC", "2099") is None, "adopted_asce7: which ASCE 7 edition each code edition uses")
    check(codelib.based_on("CBC", "2019") == ("IBC", "2018") and codelib.based_on("CBC", "2016") == ("IBC", "2015") and codelib.based_on("IBC", "2021") is None,
          "based_on: the IBC edition under each CBC edition")


# ---------- 5. the API ----------

class World:
    pass


def build(suffix):
    w = World()
    w.slug, w.id = f"cl38-{suffix}", str(uuid.uuid4())
    with owner.begin() as c:
        c.execute(text("insert into jurisdictions (id, name, slug, settings, adopted_codes) values (:i, :n, :s, '{}', '{}')"),
                  {"i": w.id, "n": f"Library {w.slug}", "s": w.slug})
    w.users = {}
    for role in ("county_admin", "review_lead", "reviewer", "outside_reviewer", "nobody"):
        u = authkit.new_user(owner, role[:6])
        if role == "outside_reviewer":
            authkit.add_membership(owner, u, w.id, role, {"applications": [], "disciplines": ["structural"]})
        elif role != "nobody":
            authkit.add_membership(owner, u, w.id, role)
        w.users[role] = u
    return w


def api(w, docs):
    print("API")
    lib = "/code-library"
    anon = TestClient(app, headers={"X-Jurisdiction": w.slug})
    check(anon.get(lib).status_code == 401 and anon.get(f"{lib}/IBC/2021/1613.2.5").status_code == 401 and anon.get(f"{lib}/editions").status_code == 401, "no session: 401")
    for role in ("county_admin", "review_lead", "reviewer", "outside_reviewer"):
        c = w.users[role].client(w.slug)
        r = c.get(lib, params={"code": "IBC", "edition": "2021", "prefix": "1613"})
        check(r.status_code == 200 and [x["section"] for x in r.json()][:2] == ["1613.1", "1613.2"], f"{role}: reads the library (/code-library)")
        check(c.get(f"{lib}/IBC/2021/1613.2.5").status_code == 200 and c.get(f"{lib}/editions").status_code == 200, f"{role}: reads one section and the editions")
    stranger = w.users["nobody"].client(w.slug)
    check(all(stranger.get(p).status_code == 404 for p in (lib, f"{lib}/editions", f"{lib}/IBC/2021/1613.2.5")), "a user with no role in the county: 404")
    c = w.users["reviewer"].client(w.slug)
    one = c.get(f"{lib}/IBC/2021/1613.2.5").json()
    check(set(one) == {"code", "edition", "section", "title", "summary", "key_values", "related", "source_note"} and one["key_values"]["sds_limits_g"] == [0.167, 0.33, 0.5],
          "one section: the entry with key values and related refs")
    check(c.get(f"{lib}/IBC/2021/9999").status_code == 404 and c.get(f"{lib}/NFPA/2021/1").status_code == 404, "no such section or code: 404")
    check(c.get(f"{lib}/ASCE7/7-16/Table 1.5-2").json()["key_values"]["seismic_Ie"]["III"] == 1.25, "a section number with a space: /code-library/ASCE7/7-16/Table%201.5-2")
    check(c.get(f"{lib}/CBC/2019/1613.2.5").json()["related"][0] == "IBC 2018 1613.2.5", "CBC 2019 1613.2.5 -> IBC 2018 1613.2.5")
    # search
    found = c.get(lib, params={"code": "IBC", "edition": "2021"}).json()
    check(len(found) == 97 and found[0]["section"] == "1603.1", "code + edition: the edition's sections in order (97)")
    check(len(c.get(lib, params={"code": "ASCE7"}).json()) == 72, "one code, every edition (ASCE 7: 35 + 37)")
    r = c.get(lib, params={"q": "expansive"}).json()
    check(len(r) >= 6 and {x["code"] for x in r} >= {"IBC", "CBC", "IRC"}, f"text search finds expansive-soil sections in several codes ({len(r)})")
    r = c.get(lib, params={"q": "liquefaction", "code": "IBC", "edition": "2021"}).json()
    check([x["section"] for x in r] == ["1803.5.11", "1803.5.12", "1803.6"] or {"1803.5.12"} <= {x["section"] for x in r}, f"q with code and edition: {[x['section'] for x in r]}")
    check(c.get(lib, params={"q": "%"}).json() == [] and c.get(lib, params={"q": "_"}).json() == [] and c.get(lib, params={"prefix": "%"}).json() == [],
          "wildcards in q and prefix are literal (nothing matches '%')")
    check(c.get(lib, params={"q": "1809.7", "code": "IBC", "edition": "2018"}).json()[0]["section"] == "1809.7", "q matches the section number too")
    check(c.get(lib, params={"code": "NFPA"}).status_code == 404, "an unknown code in the search: 404")
    check(c.get(lib, params={"q": "x" * 101}).status_code == 422, "q over 100 characters: 422")
    check(len(c.get(lib, params={"edition": "2099"}).json()) == 0, "an unknown edition: an empty list")
    eds = c.get(f"{lib}/editions").json()
    check(len(eds) == 9 and {(e["code"], e["edition"]): e["sections"] for e in eds} == SIZES, "/code-library/editions: the nine editions with their section counts")
    cbc19 = next(e for e in eds if e["code"] == "CBC" and e["edition"] == "2019")
    check(cbc19["asce7"] == "7-16" and cbc19["based_on"] == "IBC 2018", "editions list: adopted ASCE 7 and the IBC it is based on")
    # nothing writes
    for method in ("post", "put", "patch", "delete"):
        check(getattr(c, method)(f"{lib}/IBC/2021/1613.2.5").status_code == 405, f"{method.upper()} on a section: 405")
    check(getattr(c, "post")(lib, json={"code": "IBC"}).status_code == 405, "POST on the list: 405")
    # applicant: a user that owns a project in the county without a membership
    pid = str(uuid.uuid4())
    app_user = authkit.new_user(owner, "applic")
    with owner.begin() as conn:
        conn.execute(text("insert into projects (id, jurisdiction_id, name, jurisdiction, owner_user_id, permit_numbers, submission_type, cycle, new_foundations, structural_work, warnings_accepted, state, created_at) values (:i, :j, 'Applicant test', 'x', :u, '[]', 'initial', 1, false, false, false, 'in_review', now())"), {"i": pid, "j": w.id, "u": app_user.id})
    ap = app_user.client(w.slug)
    check(ap.get("/me/access").json().get("role") == "applicant", "the test applicant is an applicant in the county")
    check(ap.get(lib).status_code == 403 and ap.get(f"{lib}/IBC/2021/1613.2.5").status_code == 403 and ap.get(f"{lib}/editions").status_code == 403,
          "an applicant: 403 (the library is for staff)")
    w.project = pid


def cleanup(w):
    authkit.remove_users(owner)
    if w is None:
        return
    with owner.begin() as c:
        authkit.purge_activity(c, "jurisdiction_id = :j", j=w.id)
        for t in ("memberships", "projects"):
            c.execute(text(f"delete from {t} where jurisdiction_id = :j"), {"j": w.id})
        c.execute(text("delete from jurisdictions where id = :j"), {"j": w.id})
        c.execute(text("delete from code_sections where section = '9999.9'"))


def main():
    docs = seed_files()
    rules(docs)
    loader(docs)
    context()
    w = None
    try:
        w = build(uuid.uuid4().hex[:6])
        api(w, docs)
    finally:
        cleanup(w)
    left = scalar("select count(*) from jurisdictions where slug like 'cl38-%'") + scalar("select count(*) from users where email like '%@authkit.invalid'")
    check(left == 0, "cleanup: the test county and users are gone")
    check(scalar("select count(*) from code_sections") == sum(SIZES.values()), "the library is as the seed has it after the test")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
