"""T0.11 checks: reviewer corrections (backend/app/corrections.py, `Context`, the /corrections endpoints). No Gemini
calls, no extraction job, no findings rows.

    python validation/test24_corrections.py                    # engine part: match keys, rules, applying (no stack)
    python validation/test24_corrections.py stack <project_id> # in the api container, on the project's newest frozen version

Stack part (Oaks): through the API (FastAPI TestClient, not the shared server) corrections are added to seal dates and
a seal name, and the `seals` agent is run in memory through `Context` each time (nothing is written):
  - the seal finding changes (one sheet fewer, then the finding is gone, then "read differently" has one reading fewer);
  - the extraction rows (sheets, facts, regions, pages, documents) are byte for byte what they were;
  - bad requests are refused (field not on the allow-list, wrong type, unknown row, no change);
  - withdrawing every correction brings back exactly the first findings;
  - the corrections are deleted at the end (also when a check fails).
Across versions: inside one transaction that is rolled back, the version's files, documents, pages, sheets, facts and
regions are copied as a version 2 (new ids), and the corrections made on version 1 are found again there by match key.
The other rules (newest wins, a version-1 context never sees a version-2 correction, a correction whose row was
extracted again) are checked on that copy. Nothing of the copy is kept.
"""
import copy
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
from app import corrections  # noqa: E402

TODAY = "2026-11-12"
T0 = datetime(2026, 11, 12, 9, 0, tzinfo=timezone.utc)


def fake(version_id, target, row_id, key, field, new, who="rev", n=0):
    """A correction as `apply` reads it (the attributes of the Correction row)."""
    return SimpleNamespace(id=f"c{n}", version_id=version_id, target=target, row_id=row_id, match_key=key, field=field,
                           new_value=new, who=who, reason=None, created_at=T0 + timedelta(minutes=n))


def sheet(id="s1", number="S-101", title="Plan", seals=None, page=3, doc="d1"):
    return {"id": id, "number": number, "title": title, "page": page, "file_name": "a.pdf", "document_id": doc, "number_box": [1, 2, 3, 4],
            "sources": {"read": {"seals": seals or []}}}


def fact(id="f1", topic="bearing", doc="d1", text="2500 psf", num=2500.0, condition="allowable", quote="Allowable bearing 2500 psf"):
    return {"id": id, "topic": topic, "document_id": doc, "value_text": text, "value_num": num, "unit": "psf",
            "condition": condition, "quote": quote, "page": 7, "file_name": "r.pdf"}


DOC = {"kind": "drawings", "number": "23-045", "firm": "Acme Eng"}
REPORT = {"kind": "geotech_report", "number": "G-1", "firm": "Soils Inc"}
SEAL_A = {"name": "Lynne  Dwyer", "expiry": "5/31/2021", "license_number": "3607", "box": [1, 1, 2, 2]}
SEAL_B = {"name": "Orlando Costa", "expiry": "3-31-21", "license_number": "SE 2265", "box": [3, 3, 4, 4]}


def engine_part():
    n = 0

    def check(condition, what):
        nonlocal n
        assert condition, what
        n += 1

    # ---- the allow-list ----
    check(corrections.check("sheets", "number", " S-102 ") == "S-102", "text is trimmed")
    check(corrections.check("facts", "value_num", 3) == 3, "number accepted")
    check(corrections.check("sheets", "seals.expiry", "") == "", "an empty seal date is allowed (not read)")
    for bad in [("regions", "label", "x"), ("sheets", "discipline", "S"), ("sheets", "page_id", "x"), ("facts", "topic", "x"),
                ("facts", "value_num", "12"), ("facts", "value_num", True), ("sheets", "number", 5), ("sheets", "number", "  "),
                ("sheets", "seals.box", "x"), ("facts", "id", "x")]:
        try:
            corrections.check(*bad)
        except ValueError:
            continue
        raise AssertionError(f"{bad} should be refused")
    n += 1

    # ---- match keys: the same thing in another version, whatever the ids, pages and boxes ----
    a = sheet()
    b = {**sheet(id="other", page=9, doc="d2"), "number_box": [9, 9, 9, 9], "title": "Plan, revised"}
    check(corrections.match_key("sheets", a, DOC) == corrections.match_key("sheets", b, DOC), "sheet key ignores id, page, box, title")
    check(corrections.match_key("sheets", {**a, "number": " s-101 "}, DOC) == corrections.match_key("sheets", a, DOC), "case and spaces ignored")
    check(corrections.match_key("sheets", {**a, "number": "S-102"}, DOC) != corrections.match_key("sheets", a, DOC), "another number is another sheet")
    check(corrections.match_key("sheets", a, REPORT) != corrections.match_key("sheets", a, DOC), "document kind is part of the key")
    check(corrections.match_key("sheets", {**a, "number": None}, DOC)["title"] == "PLAN", "no number: the title")
    check(corrections.match_key("sheets", {**a, "number": None, "title": None}, DOC)["page"] == 3, "neither: file and page")
    key = corrections.match_key("sheets", a, DOC, corrections.norm("Lynne Dwyer"))
    check(key["seal"] == "LYNNE DWYER", "seal name is normalised")
    f1 = fact()
    f2 = {**fact(id="f9", doc="d7"), "page": 40, "box": [1, 1, 1, 1], "value_text": "3000 psf", "value_num": 3000.0}
    check(corrections.match_key("facts", f1, DOC) == corrections.match_key("facts", f2, DOC), "fact key ignores id, page, box and the value")
    check(corrections.match_key("facts", f1, DOC) != corrections.match_key("facts", f1, REPORT), "fact key has the document")
    check(corrections.match_key("facts", f1, DOC) != corrections.match_key("facts", {**f1, "topic": "seismic"}, DOC), "fact key has the topic")
    check(corrections.match_key("facts", f1, DOC) != corrections.match_key("facts", {**f1, "quote": "Allowable bearing 3000 psf"}, DOC),
          "a fact whose quote changed is another fact")
    try:
        corrections.match_key("regions", a, DOC)
        check(False, "regions have no key")
    except ValueError:
        n += 1

    # ---- applying ----
    k = corrections.match_key("sheets", a, DOC)
    c1 = fake("v1", "sheets", "s1", k, "number", "S-111", n=1)
    out, notes = corrections.apply("sheets", a, DOC, [c1], "v1", {"s1"})
    check(out["number"] == "S-111" and a["number"] == "S-101", "corrected copy; the row is not touched")
    check(notes == {"number": {"old": "S-101", "new": "S-111", "by": "rev", "at": c1.created_at.isoformat(), "id": "c1", "reason": None}}, "notes")
    other = sheet(id="s2", number="S-102")
    out, notes = corrections.apply("sheets", other, DOC, [c1], "v1", {"s1", "s2"})
    check(out is other and notes == {}, "a correction on one row does not touch another row of its version")
    out, notes = corrections.apply("sheets", b, DOC, [c1], "v2", {"other"})
    check(out["number"] == "S-111", "an earlier version's correction applies by key in the next version")
    out, notes = corrections.apply("sheets", {**b, "number": "S-105"}, DOC, [c1], "v2", {"other"})
    check(notes == {}, "...and not to a sheet that has another number")
    out, notes = corrections.apply("sheets", b, DOC, [c1], "v1", {"s7"})
    check(out["number"] == "S-111", "row gone from its own version (extracted again): applies by key")
    twin = sheet(id="s3")
    out, notes = corrections.apply("sheets", twin, DOC, [c1], "v1", {"s1", "s3"})
    check(notes == {}, "row still there: only that row, a twin with the same key is left alone")
    c2 = fake("v2", "sheets", "other", k, "number", "S-222", n=2)
    out, notes = corrections.apply("sheets", b, DOC, [c1, c2], "v2", {"other"})
    check(out["number"] == "S-222" and notes["number"]["old"] == "S-101", "newest wins; old is the extracted value")
    c3 = fake("v2", "sheets", "other", k, "number", "S-101", n=3)
    out, notes = corrections.apply("sheets", b, DOC, [c1, c2, c3], "v2", {"other"})
    check(out["number"] == "S-101" and notes == {}, "a correction back to the extracted value leaves nothing to list")
    c4 = fake("v1", "facts", "s1", k, "number", "x", n=4)
    out, notes = corrections.apply("sheets", a, DOC, [c4], "v1", {"s1"})
    check(notes == {}, "a correction for another table is ignored")

    # seals: found by the sheet's key and the seal's name as read; other seals and other fields stay as read
    two = sheet(seals=[SEAL_A, SEAL_B])
    ks = corrections.match_key("sheets", two, DOC, "LYNNE DWYER")
    c5 = fake("v1", "sheets", "s1", ks, "seals.expiry", "5/31/2027", n=5)
    c6 = fake("v1", "sheets", "s1", ks, "seals.name", "Lynne Dwyer", n=6)
    out, notes = corrections.apply("sheets", two, DOC, [c5, c6], "v1", {"s1"})
    seals = out["sources"]["read"]["seals"]
    check(seals[0]["expiry"] == "5/31/2027" and seals[0]["name"] == "Lynne Dwyer" and seals[1] == SEAL_B, "only the named seal is corrected")
    check(two["sources"]["read"]["seals"][0] == SEAL_A, "the row's seals are not touched (deep copy)")
    check(set(notes) == {"seals[LYNNE DWYER].expiry", "seals[LYNNE DWYER].name"}, "seal notes name the seal and the field")
    check(notes["seals[LYNNE DWYER].expiry"]["old"] == "5/31/2021", "seal old value")
    later = sheet(id="s9", seals=[SEAL_B, {**SEAL_A, "box": [7, 7, 7, 7]}])
    out, notes = corrections.apply("sheets", later, DOC, [c5], "v2", {"s9"})
    check(out["sources"]["read"]["seals"][1]["expiry"] == "5/31/2027" and out["sources"]["read"]["seals"][0] == SEAL_B,
          "next version: the seal is found by name, in whatever place it is")

    # facts
    kf = corrections.match_key("facts", f1, DOC)
    cf = fake("v1", "facts", "f1", kf, "value_num", 3000.0, n=7)
    out, notes = corrections.apply("facts", f2, DOC, [cf], "v2", {"f9"})
    check(out["value_num"] == 3000.0 and notes == {}, "value already equal to the correction: nothing listed")
    out, notes = corrections.apply("facts", {**f2, "value_num": 2400.0}, DOC, [cf], "v2", {"f9"})
    check(out["value_num"] == 3000.0 and notes["value_num"]["old"] == 2400.0, "fact value corrected by key in the next version")
    print(f"engine part: {n} checks passed")


# ---------------------------------------------------------------- stack part

def clone(session, model, rows, **fixed):
    """Copies of `rows` of `model` with new ids (generated columns skipped); `fixed` columns are replaced.
    Returns ({old id: new id}, the new objects)."""
    from app.models import new_id
    mapping, made = {}, []
    for r in rows:
        values = {c.name: getattr(r, c.name) for c in model.__table__.columns if c.name != "tsv"}
        mapping[r.id] = values["id"] = new_id()
        values.update(fixed)
        made.append(model(**values))
    session.add_all(made)
    return mapping, made


def copy_version(session, v1):
    """Version 2 of the project with copies (new ids) of version 1's files, documents, pages, sheets, facts, regions.
    Nothing is committed here."""
    from sqlalchemy import select
    from app.models import Document, Fact, Page, Region, Sheet, SubmittedFile, Version, now
    v2 = Version(project_id=v1.project_id, number=v1.number + 1, status="frozen", frozen_at=now())
    session.add(v2)
    session.flush()
    fixed = {"version_id": v2.id}
    rows = lambda model: session.scalars(select(model).where(model.version_id == v1.id)).all()
    files, _ = clone(session, SubmittedFile, rows(SubmittedFile), **fixed)
    session.flush()
    docs, made = clone(session, Document, rows(Document), **fixed)
    for d in made:
        d.file_id = files[d.file_id]
    session.flush()
    pages, made = clone(session, Page, rows(Page), **fixed)
    for p in made:
        p.file_id, p.document_id = files[p.file_id], docs.get(p.document_id)
    session.flush()
    for model in (Sheet, Fact, Region):
        _, made = clone(session, model, rows(model), **fixed)
        for r in made:
            r.page_id = pages[r.page_id]
            if hasattr(r, "document_id"):
                r.document_id = docs.get(r.document_id)
    session.flush()
    return v2


def summary(findings):
    """What the findings say, without ids: for before/after comparisons."""
    return sorted((f.kind, f.fingerprint, f.sentence, json.dumps(f.info, sort_keys=True, default=str), len(f.evidence)) for f in findings)


def stack_part(project_id):
    from sqlalchemy import delete, func, select, text
    from app.db import Session, use_dev_default
    use_dev_default()
    from app.context import Context
    from app.main import app
    from app.models import Correction, Sheet, Version
    from pipeline.agents.seals import SealsAgent, seals_of

    from authkit import admin_client
    client = admin_client()       # the seeded dev admin (scripts/seed_dev.py)
    me = client.get("/auth/me").json()["name"]
    agent = SealsAgent()
    checks = []

    def check(condition, what):
        assert condition, what
        checks.append(what)
        print("  ok:", what)

    def run(session, version_id, **kw):
        return agent.run(Context(session, version_id, **kw), {"today": TODAY})

    def extraction(session, version_id):
        """Everything in the extraction tables of the version, one JSON text per table."""
        return {t: session.execute(text(f"select coalesce(jsonb_agg(to_jsonb(x) order by id), '[]'::jsonb)::text from {t} x where version_id = :v"),
                                   {"v": version_id}).scalar() for t in ("sheets", "facts", "regions", "pages", "documents")}

    dwyer = lambda fs: [f for f in fs if f.kind == "seal.lapsed" and f.info["person"] == "DWYER" and f.info["expiry"] == "2021-05-31"]

    with Session() as session:
        v1 = session.scalars(select(Version).where(Version.project_id == project_id, Version.status == "frozen")
                             .order_by(Version.number.desc())).first()
        assert session.scalar(select(func.count()).select_from(Correction).where(Correction.project_id == project_id)) == 0, \
            "the project already has corrections; remove them first"
        base = extraction(session, v1.id)
        sheets0 = Context(session, v1.id).sheets()
        by_number = {s["number"]: s for s in sheets0}
        findings0 = run(session, v1.id)
        print(f"version {v1.number}: {len(sheets0)} sheets, {len(findings0)} seal findings")
        lapsed = dwyer(findings0)
        assert len(lapsed) == 1 and len(lapsed[0].info["sheets"]) == 5, "Oaks: Dwyer's 2021 expiry on 5 sheets is the starting point"
        sheets_2021 = list(lapsed[0].info["sheets"])
        differs0 = [f for f in findings0 if f.kind == "seal.read_differs"]
        check(all(s["corrected"] == {} for s in sheets0), "with no corrections every sheet has corrected == {}")
        check(summary(run(session, v1.id, apply_corrections=False)) == summary(findings0), "a context without corrections gives the same findings")

    made = []

    def post(**body):
        body.setdefault("who", "test24")      # ignored by the API since T1.7: the author is the logged-in user
        return client.post(f"/projects/{project_id}/corrections", json={"target": "sheets", **body})

    try:
        # ---- refused ----
        row = by_number[sheets_2021[0]]
        good = dict(row_id=row["id"], field="seals.expiry", seal="Lynne Dwyer", new_value="5/31/2027")
        for what, change, status in [("a field that is not on the allow-list", dict(field="discipline", new_value="S"), 422),
                                     ("a table that is not on the allow-list", dict(target="regions"), 422),
                                     ("a value of the wrong type", dict(field="number", new_value=12), 422),
                                     ("a seal field without the seal", dict(seal=None), 422),
                                     ("a seal the sheet does not have", dict(seal="Nobody"), 404),
                                     ("a row that is not in the version", dict(row_id="nope"), 404),
                                     ("a value equal to the extracted one", dict(new_value="5/31/2021"), 422),
                                     ("an unknown version", dict(version=9), 404)]:
            r = post(**{**good, **change})
            check(r.status_code == status, f"refused: {what} ({r.status_code})")
        check(client.get(f"/projects/{project_id}/corrections").json() == [], "nothing was stored by the refused requests")

        # ---- one seal date: the finding changes ----
        r = post(**good, reason="date misread")
        assert r.status_code == 201, r.text
        first = r.json()
        made.append(first["id"])
        check(first["who"] == me, f"`who` is the logged-in user ({me}), not the one in the body")
        check(first["old_value"] == "5/31/2021" and first["new_value"] == "5/31/2027" and first["version"] == v1.number, "old value taken from the row")
        check(first["match_key"]["number"] == row["number"].upper() and first["match_key"]["seal"] == "LYNNE DWYER", f"match key: {first['match_key']}")
        with Session() as session:
            s = next(x for x in Context(session, v1.id).sheets() if x["id"] == row["id"])
            note = s["corrected"]["seals[LYNNE DWYER].expiry"]
            check(note["old"] == "5/31/2021" and note["new"] == "5/31/2027" and note["by"] == me and note["at"], "the sheet dict says what was corrected, by whom, when")
            check([x["expiry"] for x in seals_of(s) if x["name"].upper() == "LYNNE DWYER"] == ["5/31/2027"], "the sheet dict has the new date")
            check(extraction(session, v1.id) == base, "extraction rows unchanged (5 tables, byte for byte)")
            findings1 = run(session, v1.id)
        l1 = dwyer(findings1)
        print(f"  seals finding before: {lapsed[0].sentence}")
        print(f"  seals finding after:  {l1[0].sentence}")
        check(len(l1) == 1 and len(l1[0].info["sheets"]) == 4 and row["number"] not in l1[0].info["sheets"], "Dwyer finding: 5 sheets before, 4 after")
        check(l1[0].fingerprint == lapsed[0].fingerprint and l1[0].sentence != lapsed[0].sentence, "same finding (fingerprint), new sentence")

        # ---- the other four sheets: the finding goes; a seal name: "read differently" gets shorter ----
        for number in sheets_2021[1:]:
            r = post(**{**good, "row_id": by_number[number]["id"]})
            assert r.status_code == 201, r.text
            made.append(r.json()["id"])
        r = post(row_id=by_number["S-102"]["id"], field="seals.name", seal="ROLANDO S. COSTA", new_value="ORLANDO S. COSTA")
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        with Session() as session:
            findings2 = run(session, v1.id)
            check(extraction(session, v1.id) == base, "extraction rows unchanged after 6 corrections")
        check(not dwyer(findings2), "Dwyer 2021 finding gone once all five sheets are corrected")
        differs2 = [f for f in findings2 if f.kind == "seal.read_differs"]
        check(len(differs0) == 1 and len(differs2) == 1 and len(differs2[0].info["readings"]) == len(differs0[0].info["readings"]) - 1,
              f"read-differs finding: {len(differs0[0].info['readings'])} readings before, {len(differs2[0].info['readings'])} after")
        print(f"  read-differs before: {differs0[0].sentence}")
        print(f"  read-differs after:  {differs2[0].sentence}")
        check([c["id"] for c in client.get(f"/projects/{project_id}/corrections").json()] == made, "GET lists the corrections, oldest first")

        # ---- across versions (one transaction, rolled back) ----
        with Session() as session:
            v2 = copy_version(session, v1)
            ctx2 = Context(session, v2.id)
            ids2 = {s["id"] for s in ctx2.sheets()}
            check(len(ids2) == len(sheets0) and not ids2 & {s["id"] for s in sheets0}, f"version 2 is a copy with new ids ({len(ids2)} sheets)")
            check(summary(run(session, v2.id)) == summary(findings2), "version 2: the 6 corrections are found again by match key; same findings as version 1")
            check(sum(bool(s["corrected"]) for s in ctx2.sheets()) == 5, "5 sheets of version 2 carry `corrected` (6 corrections, two on S-102)")
            # ids, pages and boxes may change: the key does not use them
            for s in session.scalars(select(Sheet).where(Sheet.version_id == v2.id, Sheet.number.is_not(None))):
                s.number_box, s.title_box, s.title = [0, 0, 1, 1], [0, 0, 1, 1], (s.title or "") + " (revised)"
                s.sources = copy.deepcopy(s.sources)
                for seal in seals_of({"sources": s.sources}):
                    seal["box"] = [5, 5, 6, 6]
            session.flush()
            check(summary(run(session, v2.id)) == summary(findings2), "titles and boxes changed in version 2: corrections still found")
            check(summary(run(session, v1.id)) == summary(findings2), "the version-1 context is unaffected by version 2")
            # newest wins: a version-2 correction (by row id) on the same seal date
            two = next(s for s in Context(session, v2.id).sheets() if s["number"] == sheets_2021[0])
            session.add(Correction(project_id=project_id, version_id=v2.id, target="sheets", row_id=two["id"], match_key=first["match_key"],
                                   field="seals.expiry", old_value="5/31/2021", new_value="5/31/2020", who="test24 v2"))
            session.flush()
            f2 = run(session, v2.id)
            check(any(f.info.get("expiry") == "2020-05-31" for f in f2), "a version-2 correction is newer than the version-1 one and wins on that sheet")
            check(summary(run(session, v1.id)) == summary(findings2), "version 1 never sees a version-2 correction")
            # a correction whose row is gone from its own version (extracted again) is found by key
            session.add(Correction(project_id=project_id, version_id=v1.id, target="sheets", row_id="gone", match_key=first["match_key"],
                                   field="seals.license_number", old_value="3607", new_value="3608", who="test24 re-extracted"))
            session.flush()
            on_sheet = next(s for s in Context(session, v1.id).sheets() if s["number"] == sheets_2021[0])
            check([x["license_number"] for x in seals_of(on_sheet) if x["name"].upper() == "LYNNE DWYER"] == ["3608"],
                  "a correction whose row id no longer exists applies by key in its own version")
            session.rollback()
        with Session() as session:
            check(session.scalar(select(func.count()).select_from(Version).where(Version.project_id == project_id)) == 1, "version 2 was rolled back")
            check(session.scalar(select(func.count()).select_from(Correction).where(Correction.project_id == project_id)) == 6, "so were the in-transaction corrections")

        # ---- withdraw: the findings come back ----
        for cid in made:
            r = client.post(f"/corrections/{cid}/withdraw")
            assert r.status_code == 200 and r.json()["withdrawn_at"], r.text
        check(client.post(f"/corrections/{made[0]}/withdraw").status_code == 409, "withdrawing twice is refused")
        check(client.post("/corrections/nope/withdraw").status_code == 404, "unknown correction: 404")
        listed = client.get(f"/projects/{project_id}/corrections").json()
        check(len(listed) == 6 and all(c["withdrawn_at"] for c in listed), "withdrawn corrections are still listed, with withdrawn_at")
        with Session() as session:
            check(summary(run(session, v1.id)) == summary(findings0), f"after withdrawing: the {len(findings0)} first findings are back, identical")
            check(all(s["corrected"] == {} for s in Context(session, v1.id).sheets()), "no sheet carries `corrected`")
            check(extraction(session, v1.id) == base, "extraction rows unchanged at the end")

        # ---- a fact value ----
        with Session() as session:
            fact0 = next(f for f in Context(session, v1.id).facts() if f["value_num"] is not None)
        r = client.post(f"/projects/{project_id}/corrections", json={"target": "facts", "row_id": fact0["id"], "field": "value_num",
                                                                      "new_value": fact0["value_num"] + 1, "who": "test24"})
        assert r.status_code == 201, r.text
        made.append(r.json()["id"])
        check(r.json()["match_key"]["topic"] == fact0["topic"] and r.json()["old_value"] == fact0["value_num"], "fact correction: topic in the key, old value from the row")
        with Session() as session:
            fact1 = next(f for f in Context(session, v1.id).facts() if f["id"] == fact0["id"])
            check(fact1["value_num"] == fact0["value_num"] + 1 and fact1["corrected"]["value_num"]["old"] == fact0["value_num"], "the fact dict has the corrected value")
            check(extraction(session, v1.id) == base, "fact row unchanged")
    finally:
        with Session() as session:
            session.execute(delete(Correction).where(Correction.project_id == project_id))
            session.commit()
            left = session.scalar(select(func.count()).select_from(Correction).where(Correction.project_id == project_id))
        print(f"test corrections deleted ({left} left)")
    print(f"stack part: {len(checks)} checks passed")


if __name__ == "__main__":
    engine_part()
    if len(sys.argv) > 2 and sys.argv[1] == "stack":
        stack_part(sys.argv[2])
