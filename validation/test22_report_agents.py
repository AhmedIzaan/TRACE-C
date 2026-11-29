"""T0.8 checks: the `report_citations` and `drawings_vs_reports` agents give the findings the Findings page built
on its own. No Gemini calls, nothing written to the database.

    python validation/test22_report_agents.py                       # engine part (fake data): rules, severities, fingerprints
    python validation/test22_report_agents.py dump <project_id> <out.json> [version_number]
                                                                    # inside the api container: runs both agents twice on a stored version
    python validation/test22_report_agents.py synthetic <dir>       # writes the fake data as API json + a dump, so `diff` and the TS run can check it too
    python validation/test22_report_agents.py diff <dump.json> <api_json_dir> <ts_out.json>
                                                                    # host: agents vs the page's own TypeScript, finding by finding

How the proof is made (run from the main folder; the worktree is mounted over the code):
 1. API json (what the page loads) into <dir>: links, sheets, documents, facts, compare from GET /projects/{id}/...
 2. TZ=UTC NODE_PATH=frontend/node_modules node validation/test22_ts_findings.cjs frontend/lib <dir> ts_out.json
    (the real frontend/lib/findings.ts, transpiled, not re-implemented)
 3. docker compose run --rm --no-deps -v <wt>/backend:/code/backend -v <wt>/pipeline:/code/pipeline
        -v <wt>/validation:/code/validation -v <tmp>:/out api python validation/test22_report_agents.py dump <id> /out/dump.json
 4. python validation/test22_report_agents.py diff dump.json <dir> ts_out.json
`diff` compares, in order: how many findings, and for each the status label, the colour (issue = red, possible =
yellow), the sentence, the second line, the page it opens on, the places it also lists (page and the fact/link
focused) and where it sits ("S-101 . p. 31"). It also checks the fingerprints are the same on both runs.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline.agents import REGISTRY, fingerprint  # noqa: E402
from pipeline.agents.drawings_vs_reports import DrawingsVsReports  # noqa: E402
from pipeline.agents.report_citations import ReportCitations, month_year  # noqa: E402

AGENTS = [DrawingsVsReports, ReportCitations]
TS_KIND = {"drawings_vs_reports": "compare", "report_citations": "citation"}
CITE_LABEL = {"cite.number_differs": "Number differs", "cite.not_submitted": "Not in submission"}


# ---- engine part: a fake context ----------------------------------------------------------------------------

class FakeCtx:
    def __init__(self, documents, facts, links, pages):
        self._d, self._f, self._l, self._p = documents, facts, links, pages

    documents = lambda self: self._d
    pages = lambda self: self._p
    facts = lambda self, topic=None: [f for f in self._f if not topic or f["topic"] == topic]
    links = lambda self, kind=None: [l for l in self._l if not kind or l["kind"] == kind]


def fake(prefix="", extra_facts=()):
    """Drawings + two reports. Ids and boxes depend on `prefix`; nothing else does."""
    doc = lambda i, **k: {"id": prefix + i, "kind": "report", "title": None, "firm": None, "date": None, "number": None,
                          "file_name": f"{i}.pdf", "first_page": 1, **k}
    docs = [doc("D", kind="drawing_set", file_name="D.pdf"),
            doc("R1", date="2018-05-01", number="A-1", firm="Acme Soils"),
            doc("R2", date="2020-07-14", number="B-2", firm="Beta Geo")]
    pages = [{"id": prefix + f"p{i}", "document_id": prefix + d, "pdf_words": 10, "ocr_words": 0, "file_name": f"{d}.pdf",
              "number": n} for i, (d, n) in enumerate([("D", 1), ("R1", 1), ("R2", 1), ("D", 2)])]

    def fact(n, doc_id, page, topic, text, num, unit):
        return {"id": f"{prefix}f{n}", "document_id": prefix + doc_id, "page_id": prefix + page, "topic": topic,
                "value_text": text, "value_num": num, "unit": unit, "condition": None, "quote": f"{topic} {text}",
                "box": [len(prefix), 0, 1, 1], "ok": True, "page": int(page[1:]) // 3 + 1 if doc_id == "D" else 1,
                "file_name": f"{doc_id}.pdf"}
    facts = [fact(1, "D", "p0", "ss", "1.5", 1.5, "g"), fact(2, "R1", "p1", "ss", "1.2", 1.2, "g"), fact(3, "R2", "p2", "ss", "1.3", 1.3, "g"),
             fact(4, "D", "p0", "fa", "1.0", 1.0, "ratio"), fact(5, "R1", "p1", "fa", "1.2", 1.2, "ratio"), fact(6, "R2", "p2", "fa", "1.4", 1.4, "ratio"),
             fact(7, "D", "p0", "allowable_bearing", "3,000", 3000, "psf"), fact(8, "R1", "p1", "allowable_bearing", "3,000", 3000, "psf"),
             fact(9, "R2", "p2", "allowable_bearing", "2,000", 2000, "psf"),
             fact(10, "D", "p0", "wind_speed", "110", 110, "mph"),    # drawing only: no finding
             fact(11, "D", "p3", "sds", "0.9", 0.9, "g"), fact(12, "R2", "p2", "sds", "0.7", 0.7, "g")]   # differs from one report only
    link = lambda i, text, parsed, to: {"id": prefix + i, "kind": "cites", "page_id": prefix + "p3", "box": [len(prefix), 1, 2, 2], "text": text,
                                        "target": parsed, "to_document_id": to and prefix + to, "page": 2, "file_name": "D.pdf"}
    links = [link("l1", "REPORT 9-9 DATED MAY 1, 2018", {"date": "2018-05-01", "numbers": ["9-9"]}, "R1"),     # number differs
             link("l2", "REPORT A-1 DATED MAY 1, 2018", {"date": "2018-05-01", "numbers": ["a1"]}, "R1"),       # agrees (punctuation ignored)
             link("l3", "REPORT 5-5 DATED JUNE 2, 2019", {"date": "2019-06-02", "numbers": ["5-5"]}, None),     # not submitted
             link("l4", "REPORT 5-5 DATED JUNE 2, 2019, AGAIN", {"date": "2019-06-02", "numbers": ["5-5"]}, None),
             link("l5", "SEE THE SOILS REPORT", {"date": None, "numbers": []}, None)]                          # names nothing
    return FakeCtx(docs, [*facts, *extra_facts], links, pages)


def test_engine():
    from pipeline.fact_read import convert

    for value, unit, quote, expected in (
        ("50%", None, "reduced by 50%", 0.5),
        ("50", "percent", "reduced by 50 percent", 0.5),
        ("50", None, "the frictional resistance is reduced by 50%", 0.5),
        ("0.5", "ratio", "ratio 0.5 with a 50% cap", 0.5),
        ("1/2", None, "ratio 1/2", 0.5),
    ):
        assert convert("passive_reduction_combined", value, unit, None, quote) == (expected, None)
    cmp_ = DrawingsVsReports().run(fake(), {})
    assert [f.kind for f in cmp_] == ["compare.older_report", "compare.differs", "compare.differs"], [f.kind for f in cmp_]   # topic order of fact_topics.yaml
    assert [f.severity for f in cmp_] == ["possible", "issue", "issue"]
    older, differs, single = cmp_
    assert differs.sentence == ("2 values on the drawings differ from the May 2018 report and Jul 2020 report. Drawings (reports): "
                                "Spectral acceleration Ss (0.2 s) 1.5 g (1.2 g or 1.3 g); Site coefficient Fa 1.0 (1.2 or 1.4)."), differs.sentence
    assert older.sentence == ("Allowable bearing pressure: the drawings say 3,000 psf, which matches the May 2018 report but not the "
                              "Jul 2020 report (2,000 psf)."), older.sentence
    assert single.sentence == ("SDS: the drawings say 0.9 g; the Jul 2020 report says 0.7 g."), single.sentence
    assert [e["role"] for e in differs.evidence] == ["drawing", "report", "report"]       # the drawing, then the two reports
    assert [e["role"] for e in older.evidence] == ["drawing", "report"]                   # only the report that differs
    assert differs.discipline is None and DrawingsVsReports.discipline == "geotech"
    assert differs.keys == ["fa", "ss", "vs", "A-1", "2018-05-01", "B-2", "2020-07-14"], differs.keys

    cit = ReportCitations().run(fake(), {})
    assert [f.kind for f in cit] == ["cite.number_differs", "cite.not_submitted", "cite.not_submitted"]
    assert all(f.severity == "possible" for f in cit)
    assert cit[0].sentence == "Cites the May 2018 report as project 9-9; that report is numbered A-1."
    assert cit[1].sentence == "Cites a report dated 2019-06-02 (project 5-5) that is not in this submission."
    assert cit[1].fingerprint == cit[2].fingerprint, "two notes citing one missing report share a fingerprint"

    # Fingerprints do not depend on ids, boxes or pages, nor on an unrelated change.
    other = fake("zz-")
    unrelated = fake(extra_facts=[{**fake().facts()[9], "id": "x", "topic": "wind_exposure", "value_text": "C", "value_num": None, "unit": "text"}])
    for agent in AGENTS:
        base = [f.fingerprint for f in agent().run(fake(), {})]
        assert base == [f.fingerprint for f in agent().run(other, {})], "fingerprints must not depend on ids"
        assert base == [f.fingerprint for f in agent().run(unrelated, {})], "an unrelated fact keeps them"
        assert base == [f.fingerprint for f in agent().run(fake(), {})], "and the same input gives the same output"
    assert differs.fingerprint == fingerprint("compare.differs", ["fa", "ss", "vs", "A-1", "2018-05-01", "B-2", "2020-07-14"])

    assert month_year("2020-07-14") == "Jul 2020" and month_year("2020-07") == "Jul 2020" and month_year(None) == ""
    assert month_year("July 2020") == "July 2020", "not an ISO date: shown as it is"
    assert set(REGISTRY) >= {"drawings_vs_reports", "report_citations"}


# ---- stack part: run on a stored version --------------------------------------------------------------------

def dump(project_id, out, number=None):
    """Inside the api container. Reads only. Runs both agents twice on one version."""
    from sqlalchemy import select
    from app.context import Context
    from app.db import Session, use_dev_default
    use_dev_default()
    from app.models import Version
    with Session() as session:
        query = select(Version).where(Version.project_id == project_id, Version.status == "frozen")
        if number:
            query = query.where(Version.number == int(number))
        version = session.scalars(query.order_by(Version.number.desc())).first()
        ctx = Context(session, version.id)
        runs = []
        for _ in range(2):
            runs.append({a.id: [{"kind": f.kind, "severity": f.severity, "sentence": f.sentence, "evidence": f.evidence, "keys": f.keys,
                                 "fingerprint": f.fingerprint, "group_key": f.group_key, "info": f.info, "discipline": f.discipline or a.discipline}
                                for f in a().run(ctx, {})] for a in AGENTS})
        pages = {p["id"]: [p["file_name"], p["number"]] for p in ctx.pages()}
        sheets = {s["page_id"]: s["number"] for s in ctx.sheets()}
    Path(out).write_text(json.dumps({"version": version.number, "runs": runs, "pages": pages, "sheets": sheets}, indent=1), encoding="utf-8")
    print(f"version {version.number}: " + ", ".join(f"{k} {len(v)}" for k, v in runs[0].items()))


def synthetic(out):
    """The fake context as the API would return it, and the agents' findings on it (for `diff`)."""
    from pipeline import fact_read
    ctx = fake()
    Path(out).mkdir(parents=True, exist_ok=True)
    docs = {d["id"]: d for d in ctx.documents()}
    facts = [{**f, "info": {}, "source": "table"} for f in ctx.facts()]
    compare = fact_read.compare([{**f, "doc": f["document_id"]} for f in facts],
                                {i: {"kind": d["kind"], "date": d["date"], "title": d["title"]} for i, d in docs.items()})
    links = [{**l, "parsed": l["target"], "target": None, "detail": None, "to_page": None, "to_file": None, "resolved": False, "info": {}}
             for l in ctx.links()]
    sheets = [{"id": "s0", "page_id": "p3", "file_name": "D.pdf", "page": 2, "number": "S-101", "sources": {}, "seal": None, "flags": []}]
    for name, rows in (("links", links), ("sheets", sheets), ("documents", ctx.documents()), ("facts", facts), ("compare", compare)):
        (Path(out) / f"{name}.json").write_text(json.dumps(rows), encoding="utf-8")
    run = {a.id: [{"kind": f.kind, "severity": f.severity, "sentence": f.sentence, "evidence": f.evidence, "keys": f.keys,
                   "fingerprint": f.fingerprint, "group_key": f.group_key, "info": f.info} for f in a().run(ctx, {})] for a in AGENTS}
    pages = {p["id"]: [p["file_name"], p["number"]] for p in ctx.pages()}
    (Path(out) / "dump.json").write_text(json.dumps({"version": "fake", "runs": [run, run], "pages": pages, "sheets": {"p3": "S-101"}}), encoding="utf-8")


def diff(dump_file, api_dir, ts_file):
    d = json.loads(Path(dump_file).read_text(encoding="utf-8"))
    ts = json.loads(Path(ts_file).read_text(encoding="utf-8"))["findings"]
    load = lambda n: json.loads((Path(api_dir) / f"{n}.json").read_text(encoding="utf-8"))
    facts, links = load("facts"), load("links")
    # what each (page, box, quote) is, so the fact/link the page focuses can be found among the evidence
    ids = {}
    for kind, rows, quote in (("fact", facts, "quote"), ("link", links, "text")):
        for r in rows:
            ids.setdefault((r["page_id"], json.dumps(r["box"]), r[quote]), set()).add(f"{kind}:{r['id']}")
    where = lambda pid: f"{d['sheets'].get(pid) or d['pages'][pid][0]} · p. {d['pages'][pid][1]}"
    problems, total = [], 0
    run1, run2 = d["runs"]
    for agent_id, kind in TS_KIND.items():
        mine, theirs = run1[agent_id], [f for f in ts if f["kind"] == kind]
        if kind == "citation":
            # The page's list is in database order inside one page (notes on the same page come back in any order);
            # the agent's is by id. Same pages in the same order, then pair the notes of a page by their sentence.
            at = {pid: i for i, pid in enumerate(d["pages"])}
            if [at[a["evidence"][0]["page_id"]] for a in mine] != sorted(at[t["pageId"]] for t in theirs):
                problems.append(f"{agent_id}: the findings are not on the same pages")
            mine = sorted(mine, key=lambda a: (at[a["evidence"][0]["page_id"]], a["sentence"]))
            theirs = sorted(theirs, key=lambda t: (at[t["pageId"]], t["sentence"]))
        total += len(theirs)
        print(f"{agent_id}: agent {len(mine)}, page {len(theirs)}")
        if len(mine) != len(theirs):
            problems.append(f"{agent_id}: {len(mine)} findings, the page has {len(theirs)}")
        for n, (a, t) in enumerate(zip(mine, theirs)):
            label = a["info"]["label"] if kind == "compare" else CITE_LABEL[a["kind"]]
            sub = a["info"]["hint"] if kind == "compare" else a["info"]["note"]
            ev = a["evidence"]
            def focus(e):
                return ids.get((e["page_id"], json.dumps(e["box"]), e["quote"]), set())
            checks = {
                "status": (label, t["status"]),
                "colour": ({"issue": "red", "possible": "yellow"}[a["severity"]], t["tone"]),
                "sentence": (a["sentence"], t["sentence"]),
                "second line": (sub, t.get("sub")),
                "opens on page": (ev[0]["page_id"], t["pageId"]),
                "where": (where(ev[0]["page_id"]), t["where"]),
                "also pages": ([e["page_id"] for e in ev[1:]], [x["pageId"] for x in t["also"]]),
                "also places": ([where(e["page_id"]) if kind == "citation" else int(where(e["page_id"]).rsplit(". ", 1)[1]) for e in ev[1:]],
                                [x["label"] if kind == "citation" else int(x["label"].rsplit(". ", 1)[1]) for x in t["also"]]),
                "focus": (True, bool(t["focus"] in focus(ev[0]))),
                "also focus": ([True] * len(ev[1:]), [bool(x["focus"] is None or x["focus"] in focus(e)) for e, x in zip(ev[1:], t["also"])]),
            }
            for name, (x, y) in checks.items():
                if x != y:
                    problems.append(f"{agent_id} #{n} {name}: agent {x!r} / page {y!r}")
    fp = lambda run: {a: [f["fingerprint"] for f in fs] for a, fs in run.items()}
    if fp(run1) != fp(run2):
        problems.append("fingerprints differ between two runs")
    stored = {a: len({f["fingerprint"] for f in fs}) for a, fs in run1.items()}
    print(f"version {d['version']}: {total} findings on the page, {sum(len(v) for v in run1.values())} from the agents, "
          f"{sum(stored.values())} rows once equal fingerprints are merged {stored}; fingerprints equal across two runs: {fp(run1) == fp(run2)}")
    for p in problems:
        print("DIFF", p)
    print(f"differences: {len(problems)}")
    return len(problems)


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "engine"
    if mode == "dump":
        dump(*sys.argv[2:5])
    elif mode == "synthetic":
        synthetic(sys.argv[2])
    elif mode == "diff":
        raise SystemExit(1 if diff(*sys.argv[2:5]) else 0)
    else:
        test_engine()
        print("engine ok")
