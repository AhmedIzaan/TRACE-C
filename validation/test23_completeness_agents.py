"""T0.9 checks: the `completeness` and `sheet_index` agents. No Gemini calls, nothing written to the database.

    python validation/test23_completeness_agents.py                    # engine part: fake context, rules, severities, fingerprints
    python validation/test23_completeness_agents.py stack <project_id> [<project_id> ...]
                                                                       # inside the api container: runs both agents twice on the
                                                                       # newest frozen version of each project, prints the findings
                                                                       # and checks the fingerprints are the same on both runs
Run the stack part from the main folder with the worktree mounted over the code:
    docker compose run --rm --no-deps -v <wt>/backend:/code/backend -v <wt>/pipeline:/code/pipeline \
        -v <wt>/validation:/code/validation api python validation/test23_completeness_agents.py stack <id> ...
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import slots as slot_rules  # noqa: E402  (the same rules ctx.slots() uses; no database needed)
from pipeline.agents import REGISTRY, fingerprint  # noqa: E402
from pipeline.agents.completeness import CompletenessAgent  # noqa: E402
from pipeline.agents.sheet_index import SheetIndexAgent  # noqa: E402

AGENTS = [CompletenessAgent, SheetIndexAgent]


# ---- engine part: a fake context ----------------------------------------------------------------------------

class FakeCtx:
    def __init__(self, application=None, files=(), documents=(), pages=(), links=(), sheets=(), regions=()):
        self.application = {"new_foundations": True, "structural_work": False, "submission_type": "initial", **(application or {})}
        self._files, self._docs, self._pages, self._links, self._sheets, self._regions = files, documents, pages, links, sheets, regions

    def slots(self):
        """What Context.slots() gives an application that pins no config version: the default template's slots for its answers."""
        content = slot_rules.default_content()
        return slot_rules.resolve(content, slot_rules.formschema.resolve(content["form"], self.application)[0])

    files = lambda self: list(self._files)
    documents = lambda self: list(self._docs)
    pages = lambda self: list(self._pages)
    sheets = lambda self: list(self._sheets)
    links = lambda self, kind=None: [l for l in self._links if not kind or l["kind"] == kind]
    regions = lambda self, kind=None: [r for r in self._regions if not kind or r["kind"] == kind]


def package(prefix="", **k):
    """A drawing set (file D) and a report (file R), as the sheets and documents steps would store them."""
    f = lambda i, slot, status="ok", sha=None: {"id": prefix + i, "slot": slot, "name": f"{i}.pdf", "file_name": f"{i}.pdf", "sha256": sha or i * 8,
                                                  "status": status, "pages": 10}
    d = lambda i, f_, kind, first, last, title=None: {"id": prefix + i, "file_id": prefix + f_, "kind": kind, "first_page": first, "last_page": last,
                                                        "title": title}
    p = lambda i, f_, doc, n: {"id": prefix + i, "file_id": prefix + f_, "document_id": prefix + doc, "number": n, "pdf_words": 50, "ocr_words": 0}
    return dict(files=[f("D", "drawings"), f("R", "geotech_report")],
                documents=[d("dd", "D", "drawing_set", 1, 10, "A Set"), d("rd", "R", "report", 1, 10, "A Report")],
                pages=[p("p1", "D", "dd", 1), p("p2", "R", "rd", 1)], **k)


def fp(findings):
    return [f.fingerprint for f in findings]


def kinds(findings):
    return [(f.kind, f.severity, f.keys) for f in findings]


def test_completeness():
    agent = CompletenessAgent()
    # 1. everything required is there: no finding. Structural work makes the calcs slot required (a warning).
    assert agent.run(FakeCtx(**package()), {}) == []
    got = agent.run(FakeCtx({"structural_work": True}, **package()), {})
    assert kinds(got) == [("complete.slot_empty", "possible", ["structural_calcs"])], kinds(got)
    assert got[0].sentence == "Required document missing: Structural calculations (required because Structural work is Yes)."
    assert got[0].evidence == [{"document_id": None, "page_id": None, "box": None, "quote": "Structural work: Yes", "source": "form", "role": "application"}]
    assert got[0].discipline is None and CompletenessAgent.discipline == "completeness"

    # 2. no report with new foundations is blocking at intake: issue. A blocked file does not fill a slot.
    pk = package()
    gone = dict(pk, files=[pk["files"][0]], documents=[pk["documents"][0]], pages=[pk["pages"][0]])
    assert kinds(agent.run(FakeCtx(**gone), {})) == [("complete.slot_empty", "issue", ["geotech_report"])]
    blocked = package()
    blocked["files"][1]["status"] = "blocked"
    assert kinds(agent.run(FakeCtx(**blocked), {})) == [("complete.slot_empty", "issue", ["geotech_report"])]
    assert agent.run(FakeCtx({"new_foundations": False}, **gone), {}) == [], "no new foundations: no report needed"
    assert kinds(agent.run(FakeCtx({"submission_type": "resubmittal"}, **package()), {})) == [("complete.slot_empty", "possible", ["correction_response"])]
    assert kinds(agent.run(FakeCtx(files=[], documents=[], pages=[], application={"new_foundations": False}), {})) == [("complete.slot_empty", "issue", ["drawings"])]

    # 3. the right kind of document in each slot: more than half of the pages decides.
    swapped = package()
    swapped["files"][0]["slot"], swapped["files"][1]["slot"] = "geotech_report", "drawings"
    got = agent.run(FakeCtx(**swapped), {})
    assert kinds(got) == [("complete.wrong_type", "possible", ["geotech_report", "D.pdf"]), ("complete.wrong_type", "possible", ["drawings", "R.pdf"])], kinds(got)
    assert got[0].sentence == '"D.pdf" is in the Geotechnical report or addendum slot but 10 of its 10 pages are drawing size (11x17 or larger). Is this the right slot?'
    assert got[1].sentence == '"R.pdf" is in the Drawing set slot but 10 of its 10 pages are not drawing size (11x17 or larger). Is this the right slot?'
    assert got[0].evidence[0]["page_id"] == "p1" and got[0].evidence[0]["quote"] == "A Set"
    some = package()
    some["documents"] = [dict(some["documents"][0], first_page=1, last_page=6), dict(some["documents"][0], id="x", kind="report", first_page=7, last_page=10)]   # 4 of 10 not drawings
    assert [f for f in agent.run(FakeCtx(**some), {}) if f.kind == "complete.wrong_type"] == []
    most = package()
    most["documents"] = [dict(most["documents"][0], first_page=1, last_page=4), dict(most["documents"][0], id="x", kind="report", first_page=5, last_page=10)]   # 6 of 10
    assert [f.kind for f in agent.run(FakeCtx(**most), {})] == ["complete.wrong_type"]

    # 4. the same file twice: one finding listing both
    twin = package()
    twin["files"].append({**twin["files"][1], "id": "R2", "name": "copy.pdf", "file_name": "copy.pdf"})
    twin["pages"].append({**twin["pages"][1], "id": "p3", "file_id": "R2"})
    got = agent.run(FakeCtx(**twin), {})
    assert kinds(got) == [("complete.duplicate_file", "possible", ["R" * 8])], kinds(got)
    assert got[0].sentence == '"copy.pdf" is the same file as "R.pdf".' and [e["page_id"] for e in got[0].evidence] == ["p2", "p3"]

    # 5. notes that mention "the report" in a set with no report: only when nothing else says it already
    link = lambda i, text, target, to=None: {"id": i, "kind": "cites", "page_id": "p1", "box": [0, 0, 1, 1], "text": text, "target": target, "to_document_id": to}
    solo = package()
    solo.update(files=solo["files"][:1], documents=solo["documents"][:1], pages=solo["pages"][:1])
    unnamed = [link("l1", "SEE THE SOILS REPORT", {"date": None, "numbers": []}), link("l2", "PER GEOTECHNICAL REPORT", {"date": None, "numbers": []})]
    got = agent.run(FakeCtx({"new_foundations": False}, links=unnamed, **solo), {})
    assert kinds(got) == [("complete.report_not_submitted", "possible", ["REPORT"])], kinds(got)
    assert got[0].sentence == "The drawings refer to a report in 2 notes, but no report is in this submission." and len(got[0].evidence) == 2
    assert agent.run(FakeCtx({"new_foundations": True}, links=unnamed, **solo), {})[0].kind == "complete.slot_empty"
    assert [f.kind for f in agent.run(FakeCtx({"new_foundations": True}, links=unnamed, **solo), {})] == ["complete.slot_empty"], "the empty slot already says it"
    named = unnamed + [link("l3", "REPORT 9-9", {"date": "2018-05-01", "numbers": ["9-9"]})]
    assert agent.run(FakeCtx({"new_foundations": False}, links=named, **solo), {}) == [], "report_citations has it"
    assert agent.run(FakeCtx({"new_foundations": False}, links=unnamed, **package()), {}) == [], "a report is in the set"

    # 6. fingerprints do not depend on ids, and the same input gives the same output
    for k in ({}, {"structural_work": True}):
        assert fp(agent.run(FakeCtx(k, **package()), {})) == fp(agent.run(FakeCtx(k, **package("zz-")), {}))
    assert fp(agent.run(FakeCtx({"structural_work": True}, **package()), {})) == [fingerprint("complete.slot_empty", ["structural_calcs"])]


def sheet_set(prefix="", titles=True):
    """One drawing set with an index: S-101, S-102 (twice), S-103, C2 (the index says C-2), S-105 (not on the index), one page with no
    number; the index also lists S-9 (not in the set) and A-1 (marked omitted). Ids differ with the prefix; nothing else does."""
    pages, sheets = [], []
    spec = [("S-101", "GENERAL NOTES", 1), ("S-102", "DETAILS", 1), ("S-102", "MORE DETAILS", 1), ("S-103", "PLAN", 1), ("C2", "GRADING", 1),
            ("S-105", "ELEVATIONS", None), (None, "SECTIONS", None)]
    for n, (num, title, indexed) in enumerate(spec, 1):
        pages.append({"id": f"{prefix}p{n}", "document_id": f"{prefix}dd", "file_id": f"{prefix}D", "number": n, "pdf_words": 40, "ocr_words": 0})
        sheets.append({"id": f"{prefix}s{n}", "page_id": f"{prefix}p{n}", "document_id": f"{prefix}dd", "page": n, "file_name": "D.pdf", "number": num,
                       "title": title, "number_box": [n, n, n + 1, n + 1] if num else None,
                       "sources": {"index": {"title": title, "page": 1} if indexed else None, "number_text": {"source": "pdf"}}})
    pages.append({"id": f"{prefix}pi", "document_id": f"{prefix}dd", "file_id": f"{prefix}D", "number": 8, "pdf_words": 40, "ocr_words": 0})
    rows = [["S-101", "GENERAL NOTES"], ["S-102", "DETAILS"], ["S-103", "PLAN"], ["C-2", "GRADING"], ["S-9", "LOST SHEET"],
            ["A-1", "RESTROOM PLAN OMIT"], ["S-100", "COVER (NOT USED)"]]
    table = {"box": [0, 0, 5, 5], "page": 8, "rows": rows, "title": "SHEET INDEX"}
    region = {"id": f"{prefix}r1", "kind": "table", "page_id": f"{prefix}pi", "box": [0, 0, 5, 5], "label": "SHEET INDEX", "info": {"table": table}}
    other = {"id": f"{prefix}r2", "kind": "table", "page_id": f"{prefix}pi", "box": [6, 6, 7, 7], "label": "NOT AN INDEX",
             "info": {"table": {"box": [6, 6, 7, 7], "page": 8, "rows": [["1", "A"], ["2", "B"]]}}}
    return dict(pages=pages, sheets=sheets, regions=[other, region])


def test_sheet_index():
    agent = SheetIndexAgent()
    got = agent.run(FakeCtx(**sheet_set()), {})
    assert sorted(kinds(got)) == sorted([
        ("sheet.duplicate_number", "possible", ["S-102"]), ("sheet.number_missing", "possible", ["SECTIONS"]),
        ("sheet.not_in_index", "possible", ["S-105"]), ("sheet.index_lists_missing", "possible", ["S-9"])]), kinds(got)
    by = {f.kind: f for f in got}
    assert by["sheet.duplicate_number"].sentence == "Sheet number S-102 is used on 2 pages (2, 3)." and len(by["sheet.duplicate_number"].evidence) == 2
    assert by["sheet.not_in_index"].sentence == "Sheet S-105 is in the set but not on the sheet index."
    assert by["sheet.index_lists_missing"].sentence == "The sheet index lists S-9 (LOST SHEET), which is not in the set."
    assert by["sheet.index_lists_missing"].evidence[0]["page_id"] == "pi" and by["sheet.index_lists_missing"].evidence[0]["box"] == [0, 0, 5, 5]
    assert by["sheet.number_missing"].sentence == "No sheet number found on page 7 of D.pdf (SECTIONS)."
    assert by["sheet.not_in_index"].evidence[0]["box"] == [6, 6, 7, 7] and by["sheet.not_in_index"].evidence[0]["source"] == "pdf"
    assert all(f.discipline is None for f in got) and SheetIndexAgent.discipline == "building"
    # C2 matches C-2; the omitted and "not used" rows are not findings
    assert not any("C" in k[2][0] or k[2][0] in ("A-1", "S-100") for k in kinds(got) if k[0] in ("sheet.index_lists_missing", "sheet.not_in_index"))

    # No index in the set: nothing to compare, but duplicates and missing numbers still show.
    bare = sheet_set()
    for s in bare["sheets"]:
        s["sources"] = {"index": None}
    assert sorted(f.kind for f in agent.run(FakeCtx(pages=bare["pages"], sheets=bare["sheets"], regions=[]), {})) == ["sheet.duplicate_number", "sheet.number_missing"]
    # Sheets matched to an index but no index table stored: the index cannot be compared, only the numbers are checked.
    no_table = agent.run(FakeCtx(pages=sheet_set()["pages"], sheets=sheet_set()["sheets"], regions=[]), {})
    assert sorted(f.kind for f in no_table) == ["sheet.duplicate_number", "sheet.number_missing"]

    # Fingerprints do not depend on ids; the same input gives the same output; an unrelated change keeps them.
    base = fp(got)
    assert base == fp(agent.run(FakeCtx(**sheet_set("zz-")), {})) and base == fp(agent.run(FakeCtx(**sheet_set()), {}))
    extra = sheet_set()
    extra["sheets"].append({**extra["sheets"][0], "id": "s9", "page_id": "p1", "page": 9, "number": "S-300", "sources": {"index": {"title": "X", "page": 1}}})
    assert set(base) <= set(fp(agent.run(FakeCtx(**extra), {})))
    assert by["sheet.duplicate_number"].fingerprint == fingerprint("sheet.duplicate_number", ["S-102"])


def test_registry():
    assert set(REGISTRY) >= {"completeness", "sheet_index"}
    for a in AGENTS:
        assert REGISTRY[a.id] is a and a.version == {"completeness": "2"}.get(a.id, "1")


def test_engine():
    test_completeness()
    test_sheet_index()
    test_registry()
    print("engine part: ok")


# ---- stack part: run on a stored version --------------------------------------------------------------------

def stack(project_ids):
    """Inside the api container. Reads only. Runs both agents twice on the newest frozen version."""
    from sqlalchemy import select
    from app.context import Context
    from app.db import Session, use_dev_default
    use_dev_default()
    from app.models import Version
    for project_id in project_ids:
        with Session() as session:
            version = session.scalars(select(Version).where(Version.project_id == project_id, Version.status == "frozen")
                                      .order_by(Version.number.desc())).first()
            ctx = Context(session, version.id)
            runs = [{a.id: a().run(ctx, {}) for a in AGENTS} for _ in range(2)]
            pages = {p["id"]: (p["file_name"], p["number"]) for p in ctx.pages()}
        assert {k: fp(v) for k, v in runs[0].items()} == {k: fp(v) for k, v in runs[1].items()}, "fingerprints differ between two runs"
        print(f"== project {project_id[:8]} version {version.number}: " + ", ".join(f"{k} {len(v)}" for k, v in runs[0].items()) + "; fingerprints equal across two runs")
        for agent_id, findings in runs[0].items():
            for f in findings:
                where = [f"{pages[e['page_id']][0]} p.{pages[e['page_id']][1]}" if e["page_id"] else "form" for e in f.evidence]
                print(f"  [{agent_id}] {f.kind} {f.severity} keys={f.keys} fp={f.fingerprint[:10]}\n      {f.sentence}\n      evidence: {where[:4]}{' ...' if len(where) > 4 else ''}")
        assert len({f.fingerprint for v in runs[0].values() for f in v}) == sum(len(v) for v in runs[0].values()), "equal fingerprints inside one run"


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "engine"
    if mode == "stack":
        stack(sys.argv[2:])
    else:
        test_engine()
