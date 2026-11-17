"""T6.5 checks: rounds and release (`app/rounds.py`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test53_release.py

One throwaway county, alice's application in review with its workflow run, comments and an internal note.
1. Only a lead or admin releases. Before release the applicant's comments list is empty and the round shows what is ready and which person's steps are still open.
2. A release while a person's step is open is 409 naming it; forced, it goes ahead and cancels the run; with nothing to send it is 422.
3. A release marks the round's unsent, unwithdrawn comments sent (a note never), records the round, moves the application to corrections_sent, emails the applicant once
   with the count, and logs round.released. A round is released once; no new comments and no edits after.
4. The applicant reads the released comments (wording, where, code section; no author, no ids, no notes); another account cannot.
5. A review with no open steps releases without force.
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
from app import workflow  # noqa: E402

check = t.check
workflow.dispatch = lambda jid, ids: None


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        admin, alice, bob = w.admin, w.alice, w.bob
        lead_u, rev_u = authkit.new_user(t.owner, "lead"), authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, lead_u, w.id, "review_lead")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        lead, rev = lead_u.client(w.slug), rev_u.client(w.slug)

        app = t.draft(w)
        t.documents(w, app)
        n = len(t.queued)
        assert t.submit(alice, w, app["id"]).status_code == 200
        t.jobs._run(t.queued[n], w.id, lambda session, job: None)
        pid = app["id"]
        assert admin.post(f"/projects/{pid}/intake/accept").status_code == 200
        mine = lambda: alice.get(f"/portal/{w.slug}/applications/{pid}/comments")

        print("before")
        check(mine().status_code == 200 and mine().json() == [], "the applicant sees no comments")
        check(rev.post(f"/projects/{pid}/rounds/release", json={}).status_code == 403, "a reviewer cannot release")
        check(alice.post(f"/projects/{pid}/rounds/release", json={}).status_code in (403, 404), "the applicant cannot")
        c1 = rev.post(f"/projects/{pid}/comments", json={"body": "Add the drawing scale to the foundation plan."}).json()
        c2 = rev.post(f"/projects/{pid}/comments", json={"body": "The soils report is missing its last page."}).json()
        c3 = rev.post(f"/projects/{pid}/comments", json={"body": "Withdrawn before release."}).json()
        note = rev.post(f"/projects/{pid}/comments", json={"kind": "note", "body": "Engineer is slow to answer; call first."}).json()
        rev.delete(f"/comments/{c3['id']}")
        with t.owner.begin() as c:    # a comment that carries a code section and evidence, as one made from a finding does
            c.execute(text("update comments set code_ref = cast(:r as jsonb) where id = :c"), {"r": '{"code": "IBC", "edition": "2021", "section": "1809.4"}', "c": c1["id"]})
        info = rev.get(f"/projects/{pid}/rounds/open").json()
        check(info["round"] == 1 and info["ready"] == 2 and info["open_steps"] == ["Review the findings"] and info["can_release"] and not info["released"], "the round shows two ready and one open step")

        print("open steps")
        r = lead.post(f"/projects/{pid}/rounds/release", json={})
        check(r.status_code == 409 and r.json()["detail"]["open"] == ["Review the findings"], "an open person's step: 409, named")
        check(t.scalar("select state from projects where id = :p", p=pid) == "in_review" and mine().json() == [], "nothing changed")
        r = lead.post(f"/projects/{pid}/rounds/release", json={"force": True})
        check(r.status_code == 201 and r.json()["round"] == 1 and r.json()["comments"] == 2, "forced: released, two comments")
        check(t.scalar("select status from workflow_runs where project_id = :p order by created_at desc limit 1", p=pid) == "cancelled", "the run with its open step was cancelled")

        print("after")
        check(t.scalar("select state from projects where id = :p", p=pid) == "corrections_sent", "the application is corrections_sent")
        check(t.scalar("select count(*) from comments where project_id = :p and released_at is not null", p=pid) == 2
              and t.scalar("select released_at from comments where id = :c", c=note["id"]) is None and t.scalar("select released_at from comments where id = :c", c=c3["id"]) is None,
              "two comments sent; the note and the withdrawn one are not")
        check(t.scalar("select comment_count from rounds where project_id = :p and number = 1", p=pid) == 2 and rev.get(f"/projects/{pid}/rounds").json()[0]["comments"] == 2, "the round is recorded")
        with t.owner.connect() as c:
            sent = [r[0] for r in c.execute(text("select payload from outbox where payload->'context'->>'link' like :l and payload->>'template' = 'application_corrections'"), {"l": f"%/{pid}"})]
        check(len(sent) == 1 and sent[0]["to"] == w.u["alice"].email and sent[0]["context"]["count"] == 2, "the applicant is emailed once, with the count")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'round.released' and payload->>'forced' = 'true'", p=pid) == 1, "round.released is logged")
        check(lead.post(f"/projects/{pid}/rounds/release", json={"force": True}).status_code == 409, "a second release: 409")
        check(rev.post(f"/projects/{pid}/comments", json={"body": "Too late."}).status_code == 409, "no new comments after release")
        check(rev.patch(f"/comments/{c1['id']}", json={"body": "Changed.", "base_version": 1}).status_code == 409, "no edits after release")
        check(rev.get(f"/projects/{pid}/rounds/open").json()["released"] is True, "the round says it was released")

        print("the applicant's view")
        got = mine().json()
        check([g["body"] for g in got] == ["Add the drawing scale to the foundation plan.", "The soils report is missing its last page."], "she reads the two comments, in order")
        check(got[0]["code"] == "IBC 2021 1809.4" and got[1]["code"] is None, "with the code section where there is one")
        check(all(set(g) == {"id", "round", "body", "answer", "where", "quote", "code", "sent_at"} for g in got), "and nothing else: no author, no ids")
        raw = mine().text
        check("Engineer is slow" not in raw and "Withdrawn before" not in raw and note["id"] not in raw, "no note, no withdrawn comment")
        check(bob.get(f"/portal/{w.slug}/applications/{pid}/comments").status_code == 404, "another account: 404")
        state = alice.get(f"/portal/{w.slug}/applications/{pid}").json()
        check(state["state"] == "corrections_sent" and state["turn"] == "applicant", "her application says it is her turn")

        print("no open steps")
        other = admin.post("/projects", json={"name": "Quiet house", "jurisdiction": "x"}).json()["id"]
        check(lead.post(f"/projects/{other}/rounds/release", json={}).status_code == 422, "nothing to send: 422")
        admin.post(f"/projects/{other}/comments", json={"body": "Show the setbacks."})
        r = lead.post(f"/projects/{other}/rounds/release", json={})
        check(r.status_code == 201 and r.json()["comments"] == 1, "a review with no open step releases without force")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
