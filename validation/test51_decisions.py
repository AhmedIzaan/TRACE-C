"""T6.2 checks: decisions on findings (`app/decisions.py`). No Gemini calls: a small test agent makes the finding.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test51_decisions.py

1. A finding starts suggested with no decision. Staff confirm, edit, dismiss and reopen it; dismissing needs a reason, editing needs the new sentence, reopening needs a
   decision to reopen, and repeating the same decision is 409. Each is a new row with who, when and why; the status and the list follow the newest one.
2. A decision survives the agent running again (the finding is rewritten, the decision is kept) and a second finding is untouched.
3. The history lists every decision oldest first; the log has finding.decided.
4. Who: the applicant and an outside reviewer cannot decide; an outside reviewer limited to another discipline cannot read its history; an unknown finding is 404.
5. The decisions cannot be changed or deleted by the app (append-only).
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.exc import DBAPIError  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import jobs  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from pipeline import agents  # noqa: E402
from pipeline.agents import Agent, Finding  # noqa: E402

check = t.check


class Fake(Agent):
    id, version, discipline = "fake_decider", "1", "structural"
    sentences = {"A": "The footing on S-2 is 18 in; the report says 24 in.", "B": "Sheet S-9 is not in the set."}

    def run(self, ctx, config):
        return [Finding(kind="fake.x", severity="issue", sentence=s, evidence=[{"document_id": "d", "page_id": "p", "box": [0, 0, 1, 1], "quote": "q", "source": "pdf", "role": "claim"}],
                        keys=[k]) for k, s in self.sentences.items()]


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    agents.REGISTRY["fake_decider"] = Fake
    try:
        admin, alice, bob = w.admin, w.alice, w.bob
        reviewer = authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, reviewer, w.id, "reviewer")
        rev = reviewer.client(w.slug)
        outside = authkit.new_user(t.owner, "out")
        pid = admin.post("/projects", json={"name": "Decide house", "jurisdiction": "x"}).json()["id"]
        authkit.add_membership(t.owner, outside, w.id, "outside_reviewer", {"applications": [pid], "disciplines": ["geotech"]})
        out = outside.client(w.slug)
        version = t.scalar("select id from versions where project_id = :p", p=pid)
        with use_jurisdiction(w.id), Session() as s:
            jobs.run_agent(s, pid, version, "fake_decider")
        flist = lambda client=admin: {f["sentence"][:9]: f for f in client.get(f"/projects/{pid}/findings").json() if f["agent"] == "fake_decider"}
        a, b = flist()["The footi"], flist()["Sheet S-9"]
        check(a["status"] == "suggested" and a["decision"] is None, "a new finding is suggested, with no decision")
        post = lambda finding, client=rev, **body: client.post(f"/findings/{finding['id']}/decision", json=body)

        print("deciding")
        check(post(a, decision="dismissed").status_code == 422 and post(a, decision="dismissed", reason="ok").status_code == 422, "dismissing needs a reason of a few words")
        check(post(a, decision="edited").status_code == 422 and post(a, decision="edited", edited_sentence="x").status_code == 422, "editing needs the new sentence")
        check(post(a, decision="reopened").status_code == 409, "nothing to reopen yet: 409")
        check(post(a, decision="maybe").status_code == 422, "an unknown decision: 422")
        r = post(a, decision="confirmed")
        check(r.status_code == 200 and r.json()["decision"] == "confirmed" and r.json()["by_name"], "confirmed, with who")
        now = flist()["The footi"]
        check(now["status"] == "confirmed" and now["decision"]["by"] == reviewer.id and now["decision"]["at"], "the list shows it: status, who, when")
        check(post(a, decision="confirmed").status_code == 409, "the same decision again: 409")
        r = post(a, decision="edited", edited_sentence="The footing on S-2 is 18 in; the soils report asks for 24 in.", reason="clearer")
        check(r.status_code == 200 and flist()["The footi"]["status"] == "edited" and flist()["The footi"]["decision"]["edited_sentence"].startswith("The footing on S-2 is 18 in; the soils"),
              "edited: the new sentence is kept next to the agent's")
        check(flist()["The footi"]["sentence"] == Fake.sentences["A"], "the agent's own sentence is never changed")
        check(post(a, decision="dismissed", reason="the engineer answered by phone").status_code == 200 and flist()["The footi"]["status"] == "dismissed", "dismissed with a reason")
        check(flist()["Sheet S-9"]["status"] == "suggested", "the other finding is untouched")

        print("a rerun")
        with use_jurisdiction(w.id), Session() as s:
            jobs.run_agent(s, pid, version, "fake_decider")
        again = flist()
        check(again["The footi"]["id"] != a["id"], "set-up: the agent rewrote its findings (new ids)")
        check(again["The footi"]["status"] == "dismissed" and again["The footi"]["decision"]["reason"] == "the engineer answered by phone",
              "the decision is still there after the agent ran again")
        check(again["Sheet S-9"]["status"] == "suggested", "and the undecided one is still suggested")
        a = again["The footi"]
        check(post(a, decision="reopened").status_code == 200 and flist()["The footi"]["status"] == "suggested", "reopened: back to suggested")
        check(post(a, decision="reopened").status_code == 409, "reopening twice: 409")

        print("history")
        hist = rev.get(f"/findings/{a['id']}/decisions").json()
        check([h["decision"] for h in hist] == ["confirmed", "edited", "dismissed", "reopened"] and all(h["by_name"] and h["at"] for h in hist), "the history lists every decision, oldest first, with who and when")
        check(hist[2]["sentence"] == Fake.sentences["A"], "each row keeps the agent's sentence of the time")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'finding.decided'", p=pid) == 4, "the log has each decision")
        check(t.scalar("select count(*) from finding_decisions where project_id = :p", p=pid) == 4, "four rows")

        print("who")
        check(alice.post(f"/findings/{a['id']}/decision", json={"decision": "confirmed"}).status_code in (403, 404), "the applicant cannot decide")
        check(out.post(f"/findings/{a['id']}/decision", json={"decision": "confirmed"}).status_code in (403, 404), "an outside reviewer cannot decide")
        check(out.get(f"/findings/{a['id']}/decisions").status_code == 404, "an outside reviewer of another discipline cannot read the history")
        check(bob.get(f"/findings/{a['id']}/decisions").status_code in (403, 404), "an outsider cannot read it")
        check(rev.post("/findings/nope/decision", json={"decision": "confirmed"}).status_code == 404, "an unknown finding: 404")
        check(admin.post(f"/findings/{again['Sheet S-9']['id']}/decision", json={"decision": "confirmed"}).status_code == 200, "a county admin can decide too")

        print("append-only")
        for sql in ("update finding_decisions set reason = 'changed'", "delete from finding_decisions"):
            with use_jurisdiction(w.id), Session() as s:
                try:
                    s.execute(text(sql))
                    s.commit()
                    refused = False
                except DBAPIError:
                    refused = True
            check(refused, f"the app cannot: {sql.split(' set')[0]}")
        check(t.scalar("select count(*) from finding_decisions where project_id = :p and reason = 'changed'", p=pid) == 0, "nothing changed")
    finally:
        agents.REGISTRY.pop("fake_decider", None)
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
