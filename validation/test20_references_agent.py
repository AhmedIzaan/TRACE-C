"""T0.6 checks: the `references` agent gives exactly the findings the Findings page showed. No Gemini calls.

    python validation/test20_references_agent.py                          # engine part: no stack, no PDFs
    python validation/test20_references_agent.py frontend <project_id> <out.json>
        # on the host (needs node and NODE_PATH, see frontend_findings.cjs): runs the real frontend code
        # (frontend/lib/findings.ts) on the project's API data and saves its reference findings
    python validation/test20_references_agent.py compare <project_id> <frontend.json>
        # inside the api container: runs the agent in memory on the project's newest frozen version, twice, and
        # diffs it with the frontend result: count, status, severity, sentence, sub-sentence, place, group, evidence.
        # Nothing is written to the database.

Engine part: a fake ctx with one callout of every status and some repeats: grouping, order, sentences, fingerprints
that do not depend on ids, pages or boxes.
"""
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pipeline import agents  # noqa: E402
from pipeline.agents.references import ReferencesAgent  # noqa: E402

TONE = {"issue": "red", "possible": "yellow"}


def link(i, page, text, status, target=None, detail=None, to_page=None, **info):
    return {"id": f"l{i}", "kind": "reference", "page_id": f"pg{page}", "page": page, "file_name": "a.pdf", "box": [i, i, i + 1, i + 1],
            "text": text, "target": {"sheet": target, "detail": detail}, "to_page": to_page, "resolved": status == "sheet",
            "info": {"status": status, "source": "pdf", **info}}


def fake_ctx(shift=0):
    """`shift` moves every row id, page index and box, as another version of the same set would."""
    sheets = [{"page_id": f"pg{p + shift}", "page": p + shift, "file_name": "a.pdf", "number": n} for p, n in [(1, "S-1"), (2, "S-2"), (6, "L-2.50")]]
    links = [
        link(1, 1, "SEE C-9", "not_in_set", "C-9", in_index=True),
        link(2, 2, "SEE C9", "not_in_set", "c 9"),                      # same cause as the first: one finding
        link(3, 2, "3/S-2", "detail_missing", "S-2", "3", to_page=2),
        link(4, 1, "5/L-2.5", "number_typo", "L-2.5", "5", to_page=6, detail_found=False),
        link(5, 1, "SEE ARCH", "discipline_missing", discipline="Architectural"),
        link(6, 2, "SEE ARCHITECTURAL", "discipline_missing", discipline="architectural"),
        link(7, 2, "1/S-1", "view", "S-1", "1", to_page=1),             # fine: no finding
        link(8, 1, "SEE NOTES", "unclear"),                              # informational: no finding
    ]
    for k, l in enumerate(links):
        l["id"] = f"x{k + shift}"
        l["page_id"], l["page"] = f"pg{l['page'] + shift}", l["page"] + shift
        l["box"] = [b + shift for b in l["box"]]
        if l["to_page"]:
            l["to_page"] += shift
    pages = [{"id": f"pg{p + shift}", "document_id": "d1"} for p in range(0, 9)]
    return SimpleNamespace(sheets=lambda: sheets, pages=lambda: pages, links=lambda kind=None: [l for l in links if kind in (None, l["kind"])])


def test_engine():
    assert agents.REGISTRY["references"] is ReferencesAgent
    found = ReferencesAgent().run(fake_ctx(), {})
    assert [f.kind for f in found] == ["ref.sheet_missing", "ref.detail_missing", "ref.number_typo", "ref.discipline_missing"], \
        "one finding per cause, in status order (the two C-9 and the two architectural callouts merged)"
    missing, detail, typo, disc = found
    assert [f.severity for f in found] == ["issue", "issue", "possible", "possible"]
    assert missing.sentence == "2 callouts point to sheet C-9, which is not in this set.", missing.sentence
    assert len(missing.evidence) == 2 and missing.info["count"] == 2
    assert missing.info["sub"] == "The sheet index lists it, but no submitted page carries that number. “SEE C-9”; “SEE C9”."
    assert detail.sentence == "“3/S-2” points to detail 3 on S-2 (p. 2), but no view with that label was found there.", detail.sentence
    assert typo.sentence == ("“5/L-2.5” points to sheet L-2.5, which is not in the set. It is most likely L-2.50 (p. 6), "
                             "with the number written short."), typo.sentence
    assert typo.info["sub"] == "Detail 5 was not found on that sheet either."
    assert disc.sentence == "2 notes point to the architectural plans, but the set has no architectural sheets.", disc.sentence
    assert missing.info["where"] == "S-1 · p. 1" and missing.keys == ["C9"] and detail.keys == ["S2", "3"]
    assert typo.keys == ["L25", "L250"] and disc.keys == ["ARCHITECTURAL"]
    assert len({f.fingerprint for f in found}) == 4 and len({f.group_key for f in found}) == 4
    moved = ReferencesAgent().run(fake_ctx(shift=40), {})
    assert [f.fingerprint for f in moved] == [f.fingerprint for f in found], "fingerprints ignore ids, pages and boxes"
    assert ReferencesAgent().run(fake_ctx(), {}) == found, "a second run gives the same findings"
    assert all(e["document_id"] == "d1" and e["role"] == "drawing" and e["quote"] for f in found for e in f.evidence)


def run_frontend(project_id, out, api="http://localhost:8002"):
    sys.path.insert(0, str(ROOT / "scripts"))
    from devlogin import headers   # logs in as the dev admin (scripts/seed_dev.py); the node script sends the same headers
    env = {**os.environ, "API_HEADERS": json.dumps(headers(api))}
    subprocess.run(["node", str(ROOT / "validation" / "frontend_findings.cjs"), api, project_id, out, "reference"], check=True, env=env)


class InOrder:
    """A ctx that gives the links in a given order (ids not listed go last), the rest as the real ctx does."""

    def __init__(self, ctx, order):
        self._ctx, self._rank = ctx, {i: n for n, i in enumerate(order)}

    def __getattr__(self, name):
        return getattr(self._ctx, name)

    def links(self, kind=None):
        return sorted(self._ctx.links(kind), key=lambda l: self._rank.get(l["id"], len(self._rank)))


def diff(fe, found):
    """Differences between the frontend's findings and the agent's, field by field."""
    diffs = []
    if len(fe) != len(found):
        diffs.append(f"count: frontend {len(fe)}, agent {len(found)}")
    for i, (a, b) in enumerate(zip(fe, found)):
        callouts = 1 + len(a["also"])
        pairs = {
            "status": (a["status"], b.info["label"]), "severity": (a["tone"], TONE[b.severity]),
            "sentence": (a["sentence"], b.sentence), "sub": (a.get("sub"), b.info["sub"]), "where": (a["where"], b.info["where"]),
            "callouts": (callouts, len(b.evidence)), "count": (callouts, b.info["count"]),
            "page": (a["pageId"], b.evidence[0]["page_id"]),
            "also pages": ([x["pageId"] for x in a["also"]], [e["page_id"] for e in b.evidence[1:]]),
            "has box": (a["focus"] is not None, b.evidence[0]["box"] is not None),
        }
        diffs += [f"#{i} {k}: frontend {x!r} / agent {y!r}" for k, (x, y) in pairs.items() if x != y]
    return diffs


def compare(project_id, frontend_json):
    from sqlalchemy import select
    from app.context import Context
    from app.db import Session, use_dev_default
    use_dev_default()
    from app.models import Version

    fe = json.loads(Path(frontend_json).read_text(encoding="utf-8"))
    order = json.loads(Path(frontend_json).with_suffix(".order.json").read_text(encoding="utf-8"))
    with Session() as session:
        version = session.scalars(select(Version).where(Version.project_id == project_id, Version.status == "frozen")
                                  .order_by(Version.number.desc())).first()
        first = ReferencesAgent().run(Context(session, version.id), {})
        second = ReferencesAgent().run(Context(session, version.id), {})
        as_page = ReferencesAgent().run(InOrder(Context(session, version.id), order), {})
    prints = [f.fingerprint for f in first]
    assert prints == [f.fingerprint for f in second], "fingerprints differ between two runs"
    assert len(set(prints)) == len(prints), "two findings share a fingerprint"
    assert sorted(prints) == sorted(f.fingerprint for f in as_page), "the same causes whatever the order of callouts"

    count = lambda items: dict(sorted(Counter(items).items()))
    print(f"version {version.number}: frontend {len(fe)} findings, agent {len(first)} findings; "
          f"callouts {sum(1 + len(f['also']) for f in fe)} / {sum(len(f.evidence) for f in first)}")
    print("frontend by status:", count(f["status"] for f in fe))
    print("agent by status:   ", count(f.info["label"] for f in first))
    print("agent by severity: ", count(f.severity for f in first))
    print("fingerprints identical across two runs:", len(prints), "of", len(prints), "(all distinct)")

    # 1. Given the callouts in the order the API gave the page, the agent equals the frontend in every field.
    exact = diff(fe, as_page)
    print("diffs, callouts in the page's order:", len(exact))
    for d in exact[:30]:
        print("  ", d)
    assert not exact, f"{len(exact)} differences"

    # 2. In the order Context gives (by row id; the API gives callouts on one page in no defined order, so the page
    # shows an arbitrary one first) the findings are the same; only which callout is shown first can differ.
    key = lambda f: (f["status"], f["tone"], f["sentence"], 1 + len(f["also"]))
    same = sorted(map(key, fe)) == sorted((f.info["label"], TONE[f.severity], f.sentence, len(f.evidence)) for f in first)
    moved = len(diff(fe, first))
    print("diffs, callouts in Context's order:", moved, "(first callout / list order only)" if same else "")
    assert same, "with Context's order the findings (status, severity, sentence, callouts) differ, not just their order"


if __name__ == "__main__":
    mode = sys.argv[1:2]
    if mode == ["frontend"]:
        run_frontend(*sys.argv[2:4])
    elif mode == ["compare"]:
        compare(*sys.argv[2:4])
        print("compare ok")
    else:
        test_engine()
        print("engine ok")
