"""T10.7 checks: collecting the examples counties allowed us to keep (`app/improvement_export.py`; B6). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test72_improvement_export.py

Two test counties make the same decisions; the first switched reuse on today, the second never did.
1. Export: only the county that switched it on; only decisions made on or after the agreement date; identifying text removed; no project, person or record id; the county's slug on each line.
2. A second run changes nothing; a changed decision replaces its line; a reopened finding leaves the set; the other counties' lines are never touched.
3. Switching off stops new copies and keeps what was given; `remove` takes that county's lines out and nothing else.
4. Every run and removal is in the platform audit log with counts only.
"""
import json
import sys
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import improvement_export as ex, jobs  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from pipeline import agents  # noqa: E402
from pipeline.agents import Agent, Finding  # noqa: E402

check = t.check
EV = [{"document_id": "d", "page_id": "p", "box": [0, 0, 1, 1], "quote": "q", "source": "pdf", "role": "claim"}]


class Fake(Agent):
    id, version, discipline = "fake_export", "1", "structural"
    sentences = {"A": "The Cedar Court Residence footing on S-2 is 18 in; Pat Engineer (pat@firm.example, 555-010-0199) says 24 in.",
                 "B": "Sheet S-9 is not in the set.", "C": "The slab on S-3 has no thickness.", "D": "Rebar on S-4 is not called out."}

    def run(self, ctx, config):
        return [Finding(kind="fake.x", severity="issue", sentence=s, evidence=EV, keys=[k]) for k, s in self.sentences.items()]


def lines(folder):
    return ex.read(folder)


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    on, off = t.build(), t.build()
    agents.REGISTRY["fake_export"] = Fake
    try:
        today = datetime.now(timezone.utc).date().isoformat()
        rev_users = {}
        project = {}
        findings = {}
        for w in (on, off):
            u = authkit.new_user(t.owner, "rev")
            authkit.add_membership(t.owner, u, w.id, "reviewer")
            rev_users[w.slug] = (u, u.client(w.slug))
            pid = w.admin.post("/projects", json={"name": "Cedar Court Residence", "jurisdiction": "x", "address": "4 Cedar Court", "engineer_name": "Pat Engineer"}).json()["id"]
            version = t.scalar("select id from versions where project_id = :p", p=pid)
            with use_jurisdiction(w.id), Session() as s:
                jobs.run_agent(s, pid, version, "fake_export")
            project[w.slug] = (pid, version)
            findings[w.slug] = {f["sentence"][:9]: f for f in w.admin.get(f"/projects/{pid}/findings").json() if f["agent"] == "fake_export"}

        def decide(w, key, **body):
            return rev_users[w.slug][1].post(f"/findings/{findings[w.slug][key]['id']}/decision", json=body)

        for w in (on, off):
            assert decide(w, "The Cedar", decision="dismissed", reason="Pat Engineer answered by phone, 555-010-0199").status_code == 200
            assert decide(w, "Sheet S-9", decision="confirmed").status_code == 200
            assert decide(w, "The slab ", decision="confirmed").status_code == 200 and decide(w, "The slab ", decision="reopened").status_code == 200
        # a decision made the day before the agreement (inserted directly: the log is append-only, so it cannot be backdated)
        pid, version = project[on.slug]
        d = findings[on.slug]["Rebar on "]
        with t.owner.begin() as c:
            c.execute(text("insert into finding_decisions (id, jurisdiction_id, project_id, version_id, agent, fingerprint, decision, reason, sentence, decided_by, created_at) "
                           "values (:i, :j, :p, :v, 'fake_export', :f, 'confirmed', null, :s, :u, :at)"),
                      {"i": str(uuid.uuid4()), "j": on.id, "p": pid, "v": version, "f": t.scalar("select fingerprint from findings where id = :i", i=d["id"]), "s": Fake.sentences["D"],
                       "u": rev_users[on.slug][0].id, "at": datetime.now(timezone.utc) - timedelta(days=2)})
        r = on.admin.put("/settings", json={"content": {"data_use": {"improve_checks": True, "agreed_by": "Pat Clerk", "agreed_on": today}}})
        assert r.status_code == 200, r.text

        with tempfile.TemporaryDirectory() as folder:
            print("the first export")
            rep = ex.export(folder)
            mine = rep.get(on.slug)
            check(mine == {"examples": 2, "added": 2, "changed": 0, "removed": 0} and off.slug not in rep, f"the county that switched it on: two examples; the other county: none ({mine})")
            rows = lines(folder)
            check({r["source"] for r in rows} == {on.slug} and {r["decision"] for r in rows} == {"dismissed", "confirmed"}, "only that county; the reopened finding and the decision before the agreement are not in")
            blob = json.dumps(rows)
            for secret in ("Cedar", "Pat Engineer", "pat@firm", "555-010-0199", "4 Cedar", project[on.slug][0], project[on.slug][1], on.id, rev_users[on.slug][0].id):
                check(secret.lower() not in blob.lower(), f"nothing identifying: {secret[:12]!r}")
            check(set(rows[0]) == {"agent", "kind", "severity", "discipline", "decision", "sentence", "reason", "edited_sentence", "key", "ref", "source"}, "the lines hold only the example, its keys and its source")
            before = (Path(folder) / ex.FILE).read_bytes()

            print("later runs")
            rep = ex.export(folder)
            check(rep[on.slug] == {"examples": 2, "added": 0, "changed": 0, "removed": 0} and (Path(folder) / ex.FILE).read_bytes() == before, "a second run changes nothing, not even the file")
            assert decide(on, "Sheet S-9", decision="edited", edited_sentence="Sheet S-9 is missing from the index.", reason="clearer").status_code == 200
            rep = ex.export(folder)
            check(rep[on.slug]["changed"] == 1 and rep[on.slug]["added"] == 0 and len(lines(folder)) == 2, "a changed decision replaces its line")
            check(any(r["decision"] == "edited" and r["edited_sentence"].startswith("Sheet S-9 is missing") for r in lines(folder)), "the line shows the new decision")
            assert decide(on, "The Cedar", decision="reopened").status_code == 200
            rep = ex.export(folder)
            check(rep[on.slug]["removed"] == 1 and len(lines(folder)) == 1, "a finding that was reopened leaves the set")
            assert decide(on, "The Cedar", decision="dismissed", reason="the engineer answered").status_code == 200
            check(ex.export(folder)[on.slug]["added"] == 1 and len(lines(folder)) == 2, "decided again: back in, once")

            print("switching off, and withdrawing")
            rows = lines(folder) + [{"source": "some-other-county", "key": "k1", "ref": "r1", "agent": "x", "decision": "confirmed", "sentence": "kept"}]
            ex.write(rows, folder)
            assert on.admin.put("/settings", json={"content": {"data_use": {"improve_checks": False}}}).status_code == 200
            assert decide(on, "The slab ", decision="confirmed").status_code == 200
            n = len(lines(folder))
            rep = ex.export(folder)
            check(on.slug not in rep and len(lines(folder)) == n, "switched off: nothing new is copied, what was given stays")
            check(ex.status(folder)[on.slug] == {"switch_on": False, "agreed_on": None, "examples_held": 2}, "status shows who holds how many")
            removed = ex.remove(on.slug, folder)
            check(removed == 2 and [r["source"] for r in lines(folder)] == ["some-other-county"], "remove takes that county's lines out and leaves the others")
            check(ex.remove(on.slug, folder) == 0, "removing twice is harmless")

        print("the audit log")
        evs = t.owner.connect().execute(text("select event, payload from platform_events where target = :t order by created_at"), {"t": f"jurisdiction:{on.id}"}).all()
        names = [e.event for e in evs]
        check(names.count("data_use.exported") == 5 and names.count("data_use.removed") == 2, f"each run and each removal is logged ({names})")
        check(all(set(e.payload) <= {"slug", "examples", "added", "changed", "removed"} for e in evs), "counts only: no content in the log")
        check(t.scalar("select count(*) from platform_events where target = :t", t=f"jurisdiction:{off.id}") == 0, "nothing logged for the county that never switched it on")
    finally:
        t.cleanup([on.id, off.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test counties are gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
