"""T7.4 checks: carry-over of comments and decisions to the next round (`comments.carry_over`). No Gemini calls: a small test agent makes the findings.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test55_carry.py

Round 1 has three sent comments (two from findings A and B, one hand-written) and a decision on A. The applicant answers and resubmits; in version 2 the checks find A but no longer B.
1. Accepting version 2 copies the three comments into round 2 as unsent drafts, once. A keeps its link with the new version's evidence; B, which the checks no longer find, is marked
   "may be resolved"; the hand-written one is copied as it is. Each copy shows the applicant's answer to the original.
2. The decision on A is still there on the new version's finding (same fingerprint).
3. A reviewer closes B's copy (and can reopen it); round 2's release sends A and the hand-written one, not B; round 1 is untouched.
4. A finding with a carried comment cannot get a second one in the round; the log has comment.carried and comment.resolved.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import comments as comments_mod, jobs, workflow  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from pipeline import agents  # noqa: E402
from pipeline.agents import Agent, Finding  # noqa: E402

check = t.check
workflow.dispatch = lambda jid, ids: None
STATE = {"tag": "v1", "only_a": False}


class Fake(Agent):
    id, version, discipline = "fake_carrier", "1", "structural"

    def run(self, ctx, config):
        ev = [{"document_id": "d", "page_id": f"page-{STATE['tag']}", "box": [1, 2, 30, 40], "quote": f"footing {STATE['tag']}", "source": "pdf", "role": "claim"}]
        out = [Finding(kind="fake.a", severity="issue", sentence="The footing on S-2 is 18 in; the soils report asks for 24 in.", evidence=ev, keys=["A"],
                       code_ref={"code": "IBC", "edition": "2021", "section": f"1809.4-{STATE['tag']}"})]
        if not STATE["only_a"]:
            out.append(Finding(kind="fake.b", severity="possible", sentence="Sheet S-9 is not in the set.", evidence=ev, keys=["B"]))
        return out


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    agents.REGISTRY["fake_carrier"] = Fake
    try:
        admin, alice = w.admin, w.alice
        lead_u, rev_u = authkit.new_user(t.owner, "lead"), authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, lead_u, w.id, "review_lead")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        lead, rev = lead_u.client(w.slug), rev_u.client(w.slug)
        base = f"/portal/{w.slug}/applications"

        app = t.draft(w)
        t.documents(w, app)
        pid = app["id"]
        n = len(t.queued)
        assert t.submit(alice, w, pid).status_code == 200
        t.jobs._run(t.queued[n], w.id, lambda session, job: None)
        assert admin.post(f"/projects/{pid}/intake/accept").status_code == 200
        v1 = t.scalar("select id from versions where project_id = :p and number = 1", p=pid)
        with use_jurisdiction(w.id), Session() as s:
            jobs.run_agent(s, pid, v1, "fake_carrier")
        found = {f["kind"]: f for f in admin.get(f"/projects/{pid}/findings").json() if f["agent"] == "fake_carrier"}
        ca = rev.post(f"/projects/{pid}/comments", json={"finding_id": found["fake.a"]["id"]}).json()
        cb = rev.post(f"/projects/{pid}/comments", json={"finding_id": found["fake.b"]["id"]}).json()
        ch = rev.post(f"/projects/{pid}/comments", json={"body": "Show the setbacks on the site plan."}).json()
        assert rev.post(f"/findings/{found['fake.a']['id']}/decision", json={"decision": "confirmed", "reason": "agreed"}).status_code == 200
        assert lead.post(f"/projects/{pid}/rounds/release", json={"force": True}).status_code == 201
        assert alice.post(f"{base}/{pid}/corrections/start").status_code == 200
        assert alice.put(f"{base}/{pid}/comments/{ca['id']}/answer", json={"body": "Footing widened to 24 in on S-2."}).status_code == 200
        n = len(t.queued)
        assert alice.post(f"{base}/{pid}/resubmit", json={"certify": True, "name": "Alice Applicant"}).status_code == 200
        t.jobs._run(t.queued[n], w.id, lambda session, job: None)
        v2 = t.scalar("select id from versions where project_id = :p and number = 2", p=pid)
        STATE.update(tag="v2", only_a=True)
        with use_jurisdiction(w.id), Session() as s:
            jobs.run_agent(s, pid, v2, "fake_carrier")

        print("accepting version 2")
        check(t.scalar("select count(*) from comments where project_id = :p and round = 2", p=pid) == 0, "set-up: nothing in round 2 yet")
        assert admin.post(f"/projects/{pid}/intake/accept").status_code == 200
        rows = {c["carried_from"]: c for c in rev.get(f"/projects/{pid}/comments").json() if c["round"] == 2}
        check(set(rows) == {ca["id"], cb["id"], ch["id"]}, "the three comments are in round 2")
        a2, b2, h2 = rows[ca["id"]], rows[cb["id"]], rows[ch["id"]]
        check(all(r["released_at"] is None and r["kind"] == "comment" for r in rows.values()), "as unsent drafts")
        check(a2["body"] == ca["body"] and a2["finding_fingerprint"] == ca["finding_fingerprint"] and a2["may_be_resolved"] is False, "A: the same wording and finding, not flagged")
        check(a2["evidence"][0]["page_id"] == "page-v2" and a2["code_ref"]["section"] == "1809.4-v2", "A: evidence and code reference come from the new version's finding")
        check(b2["may_be_resolved"] is True and b2["evidence"][0]["page_id"] == "page-v1", "B: the checks no longer find it: may be resolved, old evidence kept")
        check(h2["may_be_resolved"] is False and h2["finding_agent"] is None and h2["body"] == ch["body"], "the hand-written comment is copied as it is")
        check(a2["answer"] and a2["answer"]["body"] == "Footing widened to 24 in on S-2." and b2["answer"] is None, "A shows the applicant's answer to the original")
        with use_jurisdiction(w.id), Session() as s:
            from app.models import Project, Version
            from sqlalchemy import select
            again = comments_mod.carry_over(s, type("W", (), {"user": type("U", (), {"id": rev_u.id})()})(), s.get(Project, pid), s.scalar(select(Version).where(Version.id == v2)))
            s.rollback()
        check(again == 0, "carrying over again copies nothing")
        check(t.scalar("select count(*) from comments where project_id = :p and round = 2", p=pid) == 3, "still three in round 2")
        check(t.scalar("select count(*) from comments where project_id = :p and round = 1 and released_at is not null", p=pid) == 3, "round 1 is untouched")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'comment.carried'", p=pid) == 1, "comment.carried is logged once")

        print("decisions")
        f2 = {f["kind"]: f for f in admin.get(f"/projects/{pid}/findings").json() if f["agent"] == "fake_carrier"}
        check(set(f2) == {"fake.a"} and f2["fake.a"]["status"] == "confirmed" and f2["fake.a"]["decision"]["reason"] == "agreed", "the decision on A is on version 2's finding")
        check(rev.post(f"/projects/{pid}/comments", json={"finding_id": f2["fake.a"]["id"]}).status_code == 409, "A already has its carried comment: a second one is 409")

        print("closing and releasing")
        check(rev.post(f"/comments/{b2['id']}/resolve").json()["resolved_at"], "a reviewer closes B's copy")
        check(rev.post(f"/comments/{b2['id']}/resolve").status_code == 409, "closing twice: 409")
        check(rev.post(f"/comments/{b2['id']}/reopen").json()["resolved_at"] is None, "and can open it again")
        rev.post(f"/comments/{b2['id']}/resolve")
        check(rev.post(f"/comments/{ca['id']}/resolve").status_code == 409, "a comment already sent cannot be closed: 409")
        check(rev.get(f"/projects/{pid}/rounds/open").json()["ready"] == 2, "two comments are ready to send in round 2")
        assert lead.post(f"/projects/{pid}/rounds/release", json={"force": True}).status_code == 201
        check(t.scalar("select released_at is null from comments where id = :c", c=b2["id"]), "B's closed copy was not sent")
        mine = alice.get(f"{base}/{pid}/comments").json()
        check([(m["round"], m["body"][:12]) for m in mine] == [(1, "The footing "), (1, "Sheet S-9 is"), (1, "Show the set"), (2, "The footing "), (2, "Show the set")],
              "the applicant now has round 1's three and round 2's two (not B)")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'comment.resolved'", p=pid) == 2, "the log has each closing")
    finally:
        agents.REGISTRY.pop("fake_carrier", None)
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
