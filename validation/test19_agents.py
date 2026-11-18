"""T0.5 checks: the agent interface, fingerprints and the `agents` step. No Gemini calls.

    python validation/test19_agents.py                    # engine part: no stack, no PDFs
    python validation/test19_agents.py stack <project_id> # also runs the step on a stored version (inside the api container)

Engine part: fingerprint normalisation and stability; a dummy agent through a fake ctx.
Stack part: a throwaway agent, registered only here, runs through the real `agents` step twice on the project's
newest frozen version: identical fingerprints, no duplicate rows, a finding without evidence dropped, a failing agent
named in the summary while the others still run, no other table or the version touched. Its rows are removed at the end.
"""
import hashlib
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from pipeline import agents  # noqa: E402
from pipeline.agents import Agent, Finding, fingerprint  # noqa: E402


class SheetAgent(Agent):
    """Throwaway: one finding per sheet number, a repeat of the first (to be merged), one with no evidence."""
    id, version, discipline = "test_dummy", "1", "building"

    def run(self, ctx, config):
        sheets = [s for s in ctx.sheets() if s["number"]]
        out = []
        for s in sheets:
            ev = {"document_id": s["document_id"], "page_id": s["page_id"], "box": s["number_box"], "quote": s["number"],
                  "source": "pdf", "role": "drawing"}
            out.append(Finding("test.sheet", "info", f"Sheet {s['number']} exists.", [ev], [s["number"]], group_key="all sheets"))
        if sheets:
            s = sheets[0]
            again = {"document_id": s["document_id"], "page_id": s["page_id"], "box": s["title_box"], "quote": s["title"] or "",
                     "source": "pdf", "role": "drawing"}
            out.append(Finding("test.sheet", "info", "Same sheet, seen twice.", [again], [f" {s['number'].lower()} "]))
            out.append(Finding("test.nothing", "possible", "No evidence.", [], ["x"]))
        return out


class FailingAgent(Agent):
    id, version, discipline = "test_fail", "1", "building"

    def run(self, ctx, config):
        raise RuntimeError("broken on purpose")


def test_fingerprint():
    assert fingerprint("ref.sheet_missing", ["S-101", "5"]) == fingerprint("ref.sheet_missing", ["  s-101 ", "5"])
    assert fingerprint("k", ["a  b"]) == fingerprint("k", [" A B"]), "spaces collapse, case folds"
    assert fingerprint("k", ["a", "b"]) != fingerprint("k", ["b", "a"]), "key order counts"
    assert fingerprint("k", ["a"]) != fingerprint("other", ["a"]), "kind counts"
    assert fingerprint("k", [5]) == fingerprint("k", ["5"])
    assert fingerprint("k", ["a", "b"]) == hashlib.sha1(b"k|A|B").hexdigest(), "sha1 of kind|key|key"
    assert all(issubclass(c, Agent) and c.id == i for i, c in agents.REGISTRY.items()), "the registry maps id to class"
    assert not {"test_dummy", "test_fail"} & set(agents.REGISTRY), "the throwaway agents are never in the real registry"
    try:
        Finding("k", "bad", "s", [], [])
        raise SystemExit("a bad severity must be refused")
    except ValueError:
        pass


def test_dummy_agent_fake_ctx():
    def ctx(ids, pages):
        return SimpleNamespace(sheets=lambda: [{"id": i, "number": n, "page_id": f"p{i}", "page": pg, "document_id": "d",
                                                "number_box": [0, 0, 1, 1], "title_box": None, "title": "T"}
                                               for i, n, pg in zip(ids, ["S-101", "S-102"], pages)])
    a = SheetAgent().run(ctx(["a", "b"], [1, 2]), {})
    b = SheetAgent().run(ctx(["x", "y"], [7, 9]), {})   # other row ids and page indexes
    assert [f.fingerprint for f in a] == [f.fingerprint for f in b], "fingerprints do not depend on ids or pages"
    assert a[0].fingerprint == a[2].fingerprint, "the repeat has the same fingerprint (' s-101 ' = 'S-101')"
    assert len({f.fingerprint for f in a}) == 3


def test_stack(project_id):
    from sqlalchemy import func, select
    from app import jobs
    from app.db import Session, use_dev_default
    use_dev_default()
    from app.models import (Block, Document, Fact, Finding as Row, Link, Page, Project, Region, Section, Sheet, Statement,
                            Version)
    tables = [Page, Block, Document, Sheet, Region, Section, Statement, Link, Fact]
    with Session() as session:
        project = session.get(Project, project_id)
        version = session.scalars(select(Version).where(Version.project_id == project_id, Version.status == "frozen")
                                  .order_by(Version.number.desc())).first()
        job = SimpleNamespace(version_id=version.id)
        counts = lambda: [session.scalar(select(func.count()).select_from(t).where(t.version_id == version.id)) for t in tables]
        state = lambda: (version.number, version.status, version.frozen_at)
        before, version_before = counts(), state()
        mine = lambda: session.scalars(select(Row).where(Row.version_id == version.id, Row.agent.in_(["test_dummy", "test_fail"]))).all()
        try:
            with mock.patch.dict(agents.REGISTRY, {"test_dummy": SheetAgent, "test_fail": FailingAgent}, clear=True):
                first = jobs.step_agents(session, job, project, (0, 1))
                rows1 = mine()
                prints1 = sorted(r.fingerprint for r in rows1)
                second = jobs.step_agents(session, job, project, (0, 1))
                rows2 = mine()
                prints2 = sorted(r.fingerprint for r in rows2)
            assert not {"test_dummy", "test_fail"} & set(agents.REGISTRY), "the throwaway agents are registered only inside the test"
            numbers = {s.number for s in session.scalars(select(Sheet).where(Sheet.version_id == version.id)) if s.number}
            assert numbers, "this check needs a version with sheets"
            assert prints1 == prints2, "a second run gives identical fingerprints"
            assert len(prints2) == len(set(prints2)) == len(rows2) == len(numbers), (len(rows2), len(numbers))
            assert first["agents"]["test_dummy"]["findings"] == len(numbers) and second["agents"]["test_dummy"]["dropped_no_evidence"] == 1
            assert "test_fail" in first["errors"] and "broken on purpose" in first["errors"]["test_fail"]
            assert "test_fail" not in first["agents"], "the failing agent stored nothing; the other still ran"
            merged = [r for r in rows2 if len(r.evidence) == 2]
            assert len(merged) == 1, "the repeated finding was merged: evidence appended, not a second row"
            assert all(r.status == "suggested" and r.discipline == "building" and r.agent_version == "1" for r in rows2)
            assert counts() == before, "no other row changed"
            session.refresh(version)
            assert state() == version_before, "the version stayed frozen and unchanged"
            print(f"stack: {len(rows2)} findings, identical on the second run; merged 1; dropped 1; error named; other rows unchanged")
        finally:
            session.rollback()
            for r in mine():
                session.delete(r)
            session.commit()
        assert not mine()


if __name__ == "__main__":
    test_fingerprint()
    test_dummy_agent_fake_ctx()
    print("engine ok")
    if sys.argv[1:2] == ["stack"]:
        test_stack(sys.argv[2])
        print("stack ok")
