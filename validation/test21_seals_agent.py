"""T0.7 checks: the `seals` agent gives the same seal findings as today's frontend, and PDF signatures are read.
No Gemini calls, no writes to the database, no extraction job.

    python validation/test21_seals_agent.py                          # engine part: signatures from synthetic PDFs, dates, fake ctx
    python validation/test21_seals_agent.py ts <project_id> <dir>    # on the host: run the actual frontend TypeScript (needs node)
    python validation/test21_seals_agent.py stack <project_id> <dir> # in the api container: run the agent and compare

`ts` fetches the project's sheets from the API (http://localhost:8002, what the page uses), compiles
frontend/lib/findings.ts with tsc into <dir>/js and runs it with node (validation/test21_ts.js) for each scenario below,
with "today" fixed, and writes <dir>/ts_*.json. It finds node_modules (tsc, @carbon/icons-react) from $NODE_MODULES or
the usual frontend folders.
`stack` builds `Context(session, version_id)` for the newest frozen version, applies the same scenarios, runs the
agent in memory (nothing is written) and compares each scenario with the TypeScript output: the number of findings,
order, tone/severity, sentence, status, advice line, "where", and the pages and boxes of the evidence. It also checks
that fingerprints are the same on a second run, do not change with row ids or page numbers, and keep their place
when an unrelated sheet is added. Run it in the container the way test19 is run:
    docker compose run --rm --no-deps -v <worktree>/backend:/code/backend -v <worktree>/pipeline:/code/pipeline \
        -v <worktree>/validation:/code/validation -v <dir>:/t07 api python /code/validation/test21_seals_agent.py stack <project_id> /t07
"""
import copy
import json
import os
import subprocess
import sys
import tempfile
import urllib.request
from datetime import date
from pathlib import Path
from types import SimpleNamespace

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from pipeline import agents, signatures  # noqa: E402
from pipeline.agents import seals  # noqa: E402


API = os.environ.get("API", "http://localhost:8002")
TONE = {"red": "issue", "yellow": "possible"}

SEAL_DATES = ["5/31/2027", "3-31-21", "03/31/2026", "2027-05-31", "2027-5-3", "12.25.2025", "1/1/99", "13/45/2026", "0/0/2026",
              " 5/31/27 ", "May 31, 2027", "31 May 2027", "May 2027", "Sept. 5, 2025", "September 5 2025", "JUNE 1 2026",
              "2027/05/31", "", "garbage", "31/12/2026", "2/30/2026", "02/29/2028", "12/31/0099", "12/2019",
              "5/31/2027 exp", "2026-06-01T00:00:00", "2026-06-01 13:30"]
KNOWN_GAPS = ["Dec 25", "2026-06-01T00:00:00Z"]   # the browser guesses (year 2001) or shifts to local time; the agent says unknown
SHEET_DATES = ["JUNE 1 2026", "04/27/23", "DECEMBER 2019", "Dec. 5, 2025", "MARCH 12, 2024", "SEPT 2020", "2026-06-01",
               "", "no date here", "1st of June 2026", "JUNE 1, 2026 REV 2", "REV 3 - 05/05/2025"]


# ---- the scenarios, applied to a list of sheets (API sheets for the TypeScript, ctx sheets for the agent) ----

def _set_date(sheet, text):
    sheet["sources"].setdefault("read", {}).setdefault("title_block", {})["date"] = text


def scenarios(sheets):
    """(name, today, sheets). The first is Oaks as it is; the others change dates, seals and today to reach the
    states Oaks does not show (expired when signed, odd dates, ties between readings)."""
    base = copy.deepcopy(sheets)
    late = copy.deepcopy(sheets)
    for s in late:
        _set_date(s, "DECEMBER 1 2026")
    mixed = copy.deepcopy(sheets)
    for i, s in enumerate(mixed):
        _set_date(s, "DECEMBER 1 2026" if i % 2 == 0 else "JANUARY 2018")
        read = s["sources"].setdefault("read", {})
        seals_ = read.setdefault("seals", [])
        if i % 7 == 0:
            seals_.append({"box": None, "name": "pat o'neil-smith", "expiry": "Sept. 5, 2025", "license_number": "123"})
        if i % 7 == 3:
            seals_.append({"box": [1, 2, 3, 4], "name": "Pat O'Neil-Smith ", "expiry": "September 5 2025", "license_number": "124"})
        if i % 7 == 5:
            seals_.append({"box": None, "name": None, "expiry": "garbage", "license_number": None})
            seals_.append({"box": None, "name": "", "expiry": "13/45/2026", "license_number": "9"})
        if i % 11 == 4:
            read.setdefault("title_block", {})["seal"] = False
            read["seals"] = []
    return [("oaks_today", "2026-11-12", base), ("oaks_2021_01_01", "2021-01-01", copy.deepcopy(sheets)),
            ("oaks_expiry_day", "2026-03-31", copy.deepcopy(sheets)), ("oaks_day_after", "2026-04-01", copy.deepcopy(sheets)),
            ("dates_late", "2026-11-12", late), ("dates_mixed", "2026-11-12", mixed)]


# ---- host part: run the actual TypeScript ----

def _node_modules():
    candidates = [os.environ.get("NODE_MODULES"), REPO / "frontend/node_modules", REPO.parents[2] / "frontend/node_modules",
                  REPO.parent / "frontend-carbon/frontend/node_modules"]
    for c in candidates:
        if c and (Path(c) / "typescript/bin/tsc").exists() and (Path(c) / "@carbon/icons-react").exists():
            return Path(c)
    raise SystemExit("node_modules with typescript and @carbon/icons-react not found; set NODE_MODULES")


def ts_part(project_id, out):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    sys.path.insert(0, str(REPO / "scripts"))
    from devlogin import get_json    # logs in as the dev admin (scripts/seed_dev.py); `ts` runs on the host
    modules = _node_modules()
    sheets = get_json(API, f"/projects/{project_id}/sheets")
    (out / "sheets_api.json").write_text(json.dumps(sheets))
    js = out / "js"
    subprocess.run(["node", str(modules / "typescript/bin/tsc"), str(REPO / "frontend/lib/findings.ts"), "--outDir", str(js),
                    "--rootDir", str(REPO / "frontend"), "--module", "commonjs", "--target", "es2020", "--moduleResolution", "node",
                    "--esModuleInterop", "--skipLibCheck", "--jsx", "react-jsx", "--noEmitOnError", "false"],
                   capture_output=True)   # type errors about the Carbon icons and "@/components" are expected; the JS is emitted
    env = {**os.environ, "TS_OUT": str(js), "NODE_PATH": str(modules)}
    run = lambda *args: json.loads(subprocess.run(["node", str(REPO / "validation/test21_ts.js"), *args], env=env, check=True,
                                                  capture_output=True, text=True, encoding="utf-8").stdout)
    for name, today, variant in scenarios(sheets):
        path = out / f"in_{name}.json"
        path.write_text(json.dumps(variant))
        found = run("findings", str(path), today)
        (out / f"ts_{name}.json").write_text(json.dumps(found))
        print(f"ts {name}: today {today}, {len(found)} seal findings")
    battery = out / "dates_in.json"
    battery.write_text(json.dumps({"seal": SEAL_DATES + KNOWN_GAPS, "sheet": SHEET_DATES}))
    (out / "dates_ts.json").write_text(json.dumps(run("dates", str(battery))))
    print("ts dates written")


# ---- engine part ----

def test_signature_reader():
    """A synthetic PDF with one signed and one empty signature field (built here, not stored)."""
    import pymupdf
    assert signatures.pdf_date("D:20260512103000-04'00'") == "2026-05-12T10:30:00-04:00"
    assert signatures.pdf_date("D:20260512103000Z") == "2026-05-12T10:30:00Z"
    assert signatures.pdf_date("D:20260512") == "2026-05-12" and signatures.pdf_date("nonsense") is None

    doc = pymupdf.open()
    page = doc.new_page()
    for name, rect in (("SigOne", (50, 50, 200, 100)), ("SigEmpty", (50, 150, 200, 200))):
        w = pymupdf.Widget()
        w.field_type, w.field_name, w.rect = pymupdf.PDF_WIDGET_TYPE_SIGNATURE, name, pymupdf.Rect(*rect)
        page.add_widget(w)
    sig = doc.get_new_xref()
    doc.update_object(sig, "<</Type/Sig/Filter/Adobe.PPKLite/SubFilter/adbe.pkcs7.detached/Name(Jane Doe, PE)"
                           "/M(D:20260512103000-04'00')/Reason(I approve this document)/Location(Austin)"
                           "/ByteRange[0 100 200 300]/Contents<AABB>>>")
    one = next(w for w in page.widgets() if w.field_name == "SigOne")
    doc.xref_set_key(one.xref, "V", f"{sig} 0 R")
    path = Path(tempfile.mkdtemp()) / "synthetic.pdf"
    doc.save(str(path))
    found = signatures.read(pymupdf.open(str(path)), file_size=500)
    assert [f["field_name"] for f in found] == ["SigOne", "SigEmpty"], found
    one, empty = found
    assert one["signed"] and not empty["signed"]
    assert (one["signer"], one["date"], one["reason"], one["location"], one["format"]) == (
        "Jane Doe, PE", "2026-05-12T10:30:00-04:00", "I approve this document", "Austin", "adbe.pkcs7.detached")
    assert one["covered_to"] == 500 and one["page"] == 1 and one["box"] == [50.0, 50.0, 200.0, 100.0], one
    assert empty["signer"] is None and empty["covered_to"] is None
    blank = pymupdf.open()
    blank.new_page()
    assert signatures.read(blank, 10) == [], "a PDF with no signature fields gives nothing"
    return found


def fake_ctx(sheets, regions=()):
    """A ctx with only what the agent reads."""
    pages = [{"id": s["page_id"], "document_id": s["document_id"]} for s in sheets]
    return SimpleNamespace(sheets=lambda: sheets, pages=lambda: pages, regions=lambda kind=None: [r for r in regions if r["kind"] == kind])


def _sheet(i, number, seal_list, date_text, seal_flag=None):
    return {"id": f"s{i}", "page_id": f"p{i}", "document_id": "d1", "file_name": "drawings.pdf", "page": i, "number": number,
            "title": f"T{i}", "sources": {"read": {"seals": seal_list, "title_block": {"date": date_text, "seal": seal_flag}}}}


def test_signature_findings(found):
    one = [f for f in found if f["signed"]][0]
    sheets = [_sheet(1, "S-101", [], "JUNE 1 2026")]
    region = lambda f, size: {"kind": "signature", "page_id": "p1", "page": 1, "file_name": "drawings.pdf", "box": f["box"],
                              "label": f["signer"], "info": {k: v for k, v in {**f, "file_size": size}.items() if k not in ("page", "box")}}
    empty = [f for f in found if not f["signed"]][0]
    ctx = fake_ctx(sheets, [region(one, 500), region(empty, 500)])
    out = seals.SealsAgent().run(ctx, {"today": "2026-11-12"})
    assert [f.kind for f in out] == ["seal.digital_signature"], [f.kind for f in out]   # the empty field makes no finding
    f = out[0]
    assert f.severity == "info" and f.evidence[0]["page_id"] == "p1" and f.evidence[0]["box"] == one["box"]
    assert f.sentence == "Sheet S-101 carries a digital signature by Jane Doe, PE on May 12, 2026. The signature was read, not checked.", f.sentence
    after = seals.SealsAgent().run(fake_ctx(sheets, [region(one, 900)]), {"today": "2026-11-12"})
    assert [f.kind for f in after] == ["seal.digital_signature", "seal.signature_changed_after"], [f.kind for f in after]
    assert after[1].severity == "possible" and after[1].info == {"covered_to": 500, "file_size": 900}
    renamed = fake_ctx([_sheet(9, "S-101", [], "JUNE 1 2026")], [{**region(one, 500), "page_id": "p9", "page": 9}])
    again = seals.SealsAgent().run(renamed, {"today": "2026-11-12"})
    assert again[0].fingerprint == out[0].fingerprint, "the fingerprint does not depend on page ids or numbers"


def test_fake_ctx_states():
    """The three states by hand, so the red path is checked even though Oaks has none."""
    chiu = {"box": [1, 1, 2, 2], "name": "IVAN CHIU", "expiry": "3/31/2020", "license_number": "C1"}
    sheets = [_sheet(1, "A-1", [chiu], "JUNE 1 2026"), _sheet(2, "A-2", [chiu], "JUNE 1 2019"), _sheet(3, "A-3", [], "JUNE 1 2019", False)]
    out = seals.SealsAgent().run(fake_ctx(sheets), {"today": "2026-11-12"})
    by_kind = {f.kind: f for f in out}
    assert list(by_kind) == ["seal.expired_when_signed", "seal.missing"], list(by_kind)
    e = by_kind["seal.expired_when_signed"]
    assert e.severity == "issue" and e.sentence == "Ivan Chiu, licence C1: the seal expired Mar 31, 2020, before the date on A-1." and len(e.evidence) == 2
    assert e.keys == ["CHIU", "2020-03-31"] and by_kind["seal.missing"].keys == ["A-3"]
    assert seals.SealsAgent().run(fake_ctx(sheets), {"today": "2020-03-31"}) [0].kind == "seal.missing", "valid through its expiry day"
    assert not [f for f in seals.SealsAgent().run(fake_ctx(sheets[:2]), {"today": "2020-03-31"})]


# ---- container part ----

def _ids_changed(ctx):
    """The same version with other row ids and page numbers, plus an unrelated unsealed sheet."""
    from copy import deepcopy
    class Changed:
        def __getattr__(self, name):
            return getattr(ctx, name)

        def sheets(self):
            out = []
            for s in ctx.sheets():
                s = deepcopy(s)
                s["id"], s["page"] = "x" + s["id"], s["page"] + 100
                out.append(s)
            extra = deepcopy(out[0])
            extra.update(id="extra", number="ZZ-9", title="An unrelated sheet", page_id="extra-page")
            extra["sources"] = {"read": {"seals": [], "title_block": {"seal": False}}}
            return out + [extra]
    return Changed(), "ZZ-9"


class _Sheets:
    def __init__(self, ctx, sheets):
        self.ctx, self._sheets = ctx, sheets

    def sheets(self):
        return self._sheets

    def __getattr__(self, name):
        return getattr(self.ctx, name)


def compare(name, ts, found):
    """Differences between the TypeScript findings and the agent's, as a list of text lines."""
    diffs = []
    if len(ts) != len(found):
        diffs.append(f"{name}: {len(ts)} findings in TS, {len(found)} from the agent")
    for i, (t, a) in enumerate(zip(ts, found)):
        label = f"{name}[{i}]"
        if TONE[t["tone"]] != a.severity:
            diffs.append(f"{label} severity {t['tone']} vs {a.severity}")
        for field, mine in (("sentence", a.sentence), ("status", a.info["status"]), ("sub", a.info["sub"]), ("where", a.info["where"])):
            if t[field] != mine:
                diffs.append(f"{label} {field}:\n  TS    {t[field]!r}\n  agent {mine!r}")
        if [x["pageId"] for x in t["targets"]] != [e["page_id"] for e in a.evidence]:
            diffs.append(f"{label} evidence pages differ")
        # "No seal found" has no box in the frontend; the agent points at the title block region instead (more evidence, same page).
        if a.kind != "seal.missing" and [x["box"] for x in t["targets"]] != [e["box"] for e in a.evidence]:
            diffs.append(f"{label} evidence boxes differ")
    return diffs


def test_dates(directory):
    ts = json.loads((Path(directory) / "dates_ts.json").read_text())
    ts_gaps, ts["seal"] = ts["seal"][len(SEAL_DATES):], ts["seal"][:len(SEAL_DATES)]
    mine_seal = [seals.parse_seal_date(t) for t in SEAL_DATES]
    mine_sheet = [seals.sheet_date({"sources": {"read": {"title_block": {"date": t}}}}) for t in SHEET_DATES]
    iso = lambda d: d.isoformat() if d else None
    bad = [(t, a, iso(b)) for t, a, b in zip(SEAL_DATES, ts["seal"], mine_seal) if a != iso(b)]
    bad += [("sheet:" + t, a, iso(b)) for t, a, b in zip(SHEET_DATES, ts["sheet"], mine_sheet) if a != iso(b)]
    print(f"dates: {len(SEAL_DATES)} seal dates and {len(SHEET_DATES)} sheet dates parsed by the frontend and the agent; {len(bad)} differ")
    for b in bad:
        print("   differs:", b)
    gaps = [(t, iso(seals.parse_seal_date(t))) for t in KNOWN_GAPS]
    print(f"   known gaps (frontend gives {ts_gaps}; agent says unknown): {gaps}")
    assert all(g[1] is None for g in gaps)
    return bad


def stack_part(project_id, directory):
    from sqlalchemy import select
    from app.db import Session, use_dev_default
    use_dev_default()
    from app.models import Version
    from app.context import Context
    directory = Path(directory)
    all_diffs, total = [], 0
    with Session() as session:
        version = session.scalars(select(Version).where(Version.project_id == project_id, Version.status == "frozen")
                                  .order_by(Version.number.desc())).first()
        ctx = Context(session, version.id)
        base_sheets = ctx.sheets()
        print(f"version {version.number}: {len(base_sheets)} sheets")
        agent = seals.SealsAgent()
        api = json.loads((directory / "sheets_api.json").read_text())
        assert [s["page_id"] for s in api] == [s["page_id"] for s in base_sheets], "the API and the context list the same sheets"
        for name, today, variant in scenarios(base_sheets):
            ts = json.loads((directory / f"ts_{name}.json").read_text())
            run1 = agent.run(_Sheets(ctx, variant), {"today": today})
            run2 = agent.run(_Sheets(ctx, variant), {"today": today})
            diffs = compare(name, ts, run1)
            assert [f.fingerprint for f in run1] == [f.fingerprint for f in run2], f"{name}: fingerprints differ between runs"
            assert len({f.fingerprint for f in run1}) == len(run1), f"{name}: two findings share a fingerprint"
            assert all(f.evidence for f in run1)
            kinds = {}
            for f in run1:
                kinds[f.kind] = kinds.get(f.kind, 0) + 1
            print(f"{name:18} today {today}: TS {len(ts)} | agent {len(run1)} {kinds} | diffs {len(diffs)} | fingerprints stable")
            total += len(run1)
            all_diffs += diffs
            if name == "oaks_today":
                for f in run1:
                    print(f"   {f.kind} [{f.severity}] keys={f.keys} evidence={len(f.evidence)}: {f.sentence[:110]}")
                assert not [f for f in agent.run(ctx, {"today": today}) if f.kind.startswith("seal.digital") or f.kind.endswith("changed_after")], \
                    "Oaks has no digital signatures"
                before = [f.fingerprint for f in run1]
                changed, extra_number = _ids_changed(_Sheets(ctx, variant))
                after = agent.run(changed, {"today": today})
                assert set(before) <= {f.fingerprint for f in after}, "fingerprints survive other row ids, page numbers and an unrelated sheet"
                new = [f for f in after if f.fingerprint not in before]
                assert len(new) == 1 and new[0].kind == "seal.missing" and new[0].keys == [extra_number], [f.kind for f in new]
                print(f"   unrelated change: all {len(before)} fingerprints kept; 1 new finding, for the added sheet")
        # the default "today" (no config) is the real date
        assert agent.run(ctx, {}) is not None
    all_diffs += [f"dates: {b}" for b in test_dates(directory)]
    for d in all_diffs:
        print("DIFF", d)
    print(f"total findings compared: {total}; differences: {len(all_diffs)}")
    assert not all_diffs


if __name__ == "__main__":
    mode = sys.argv[1] if len(sys.argv) > 1 else "engine"
    if mode == "ts":
        ts_part(sys.argv[2], sys.argv[3])
    elif mode == "stack":
        stack_part(sys.argv[2], sys.argv[3])
    else:
        found = test_signature_reader()
        test_signature_findings(found)
        test_fake_ctx_states()
        assert "seals" in agents.REGISTRY and agents.REGISTRY["seals"] is seals.SealsAgent
        print("engine ok")
