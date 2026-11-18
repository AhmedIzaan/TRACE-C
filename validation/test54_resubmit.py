"""T7.2 checks: the applicant answers the county's comments and resubmits (`app/applications.py`). No Gemini calls: extraction is caught and the worker body run empty.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test54_resubmit.py

A full second round on one throwaway county: submit v1 → intake → accept → comments → release → the applicant corrects → v2 → intake → accept (round 2).
1. After release the applicant lists comments with ids; starting corrections makes version 2, open, with copies of version 1's files (the same stored objects); starting
   again changes nothing; only the owner, only while it is her turn.
2. Answers: optional, one per comment, editable, empty removes; only to a released comment of her application; staff see the answer next to the comment.
3. Resubmit: needs the certification and a changed file or an answer; the same checks as the first submit (a required document missing, a file blocked); then version 2
   is frozen, extraction queued, the state processing, the application a resubmittal (cycle 2), the activity row says what changed.
4. The worker moves it to intake; staff accept it into review: round 2 on version 2, its workflow starts, comments are allowed again, and round 2 can be released.
5. An application returned at intake goes the same way: the applicant starts corrections, changes a file and resubmits.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf  # noqa: E402
from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import workflow  # noqa: E402

check = t.check
workflow.dispatch = lambda jid, ids: None


def other_pdf(label):
    doc = pymupdf.open()
    doc.new_page(width=1728, height=1152).insert_text((72, 72), f"S-01 FOUNDATION PLAN, CORRECTED {label}", fontsize=24)
    return doc.tobytes()


def to_intake(w, pid, queued_from):
    t.jobs._run(t.queued[queued_from], w.id, lambda session, job: None)
    assert t.scalar("select state from projects where id = :p", p=pid) == "intake"


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        admin, alice, bob = w.admin, w.alice, w.bob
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
        to_intake(w, pid, n)
        assert admin.post(f"/projects/{pid}/intake/accept").status_code == 200
        c1 = rev.post(f"/projects/{pid}/comments", json={"body": "Add the drawing scale to the foundation plan."}).json()
        c2 = rev.post(f"/projects/{pid}/comments", json={"body": "The soils report is missing its last page."}).json()
        note = rev.post(f"/projects/{pid}/comments", json={"kind": "note", "body": "internal"}).json()
        check(alice.post(f"{base}/{pid}/corrections/start").status_code == 409, "before the county sends comments there is nothing to correct: 409")
        assert lead.post(f"/projects/{pid}/rounds/release", json={"force": True}).status_code == 201

        print("starting")
        mine = alice.get(f"{base}/{pid}/comments").json()
        check([m["id"] for m in mine] == [c1["id"], c2["id"]] and all(m["answer"] is None for m in mine), "she lists the two comments, with ids and no answers yet")
        check(bob.post(f"{base}/{pid}/corrections/start").status_code == 404, "another account cannot start her corrections: 404")
        r = alice.post(f"{base}/{pid}/corrections/start")
        v = {x["number"]: x for x in r.json()["versions"]}
        check(r.status_code == 200 and set(v) == {1, 2} and v[2]["status"] == "open" and v[1]["status"] == "frozen" and len(v[2]["files"]) == len(v[1]["files"]) > 0,
              "version 2 is open with copies of version 1's files")
        check({f["sha256"] for f in v[2]["files"]} == {f["sha256"] for f in v[1]["files"]}, "the same content: nothing was uploaded again")
        check(t.scalar("select count(distinct object_key) from files where project_id = :p", p=pid) == len(v[1]["files"]), "and the same stored objects")
        check(len(alice.post(f"{base}/{pid}/corrections/start").json()["versions"]) == 2, "starting again changes nothing")
        check(t.scalar("select state from projects where id = :p", p=pid) == "corrections_sent", "it is still her turn")

        print("answers")
        check(alice.put(f"{base}/{pid}/comments/{c1['id']}/answer", json={"body": "  Added to S-2 and S-3.  "}).json() == {"body": "Added to S-2 and S-3."}, "she answers the first comment")
        check(alice.put(f"{base}/{pid}/comments/{c1['id']}/answer", json={"body": "Added the scale to S-2, S-3 and S-4."}).status_code == 200
              and t.scalar("select count(*) from comment_answers where comment_id = :c", c=c1["id"]) == 1, "she changes it: still one answer")
        check(alice.put(f"{base}/{pid}/comments/{note['id']}/answer", json={"body": "x"}).status_code == 404, "an internal note cannot be answered (she cannot see it): 404")
        check(alice.put(f"{base}/{pid}/comments/nope/answer", json={"body": "x"}).status_code == 404, "an unknown comment: 404")
        check(bob.put(f"{base}/{pid}/comments/{c1['id']}/answer", json={"body": "x"}).status_code == 404, "another account: 404")
        check(alice.put(f"{base}/{pid}/comments/{c2['id']}/answer", json={"body": "x" * 2001}).status_code == 422, "over 2000 characters: 422")
        staff = {c["id"]: c for c in rev.get(f"/projects/{pid}/comments").json()}
        check(staff[c1["id"]]["answer"]["body"].endswith("S-4.") and staff[c2["id"]]["answer"] is None, "staff see the answer next to the comment")
        check(alice.get(f"{base}/{pid}/comments").json()[0]["answer"].endswith("S-4."), "and she sees her own")
        alice.put(f"{base}/{pid}/comments/{c2['id']}/answer", json={"body": "On it."})
        check(alice.put(f"{base}/{pid}/comments/{c2['id']}/answer", json={"body": "   "}).json() == {"body": None}
              and t.scalar("select count(*) from comment_answers where comment_id = :c", c=c2["id"]) == 0, "an empty answer removes it")

        print("resubmit")
        check(alice.post(f"{base}/{pid}/resubmit", json={"certify": False, "name": "Alice"}).status_code == 422, "without the certification: 422")
        r = alice.post(f"{base}/{pid}/resubmit", json={"certify": True, "name": "Alice Applicant"})
        check(r.status_code == 200 and r.json()["state"] == "processing", "with an answer and no file change it goes (answers alone are a response)")
        # that sent it: start the same journey again on a second application to test the other paths
        n = len(t.queued)
        check(len(t.queued) >= 1 and t.scalar("select count(*) from jobs where project_id = :p and kind = 'extraction'", p=pid) == 2, "a second extraction job is queued for version 2")
        check(t.scalar("select status from versions where project_id = :p and number = 2", p=pid) == "frozen", "version 2 is frozen")
        check(t.scalar("select submission_type || cycle from projects where id = :p", p=pid) == "resubmittal2", "the application is a resubmittal, cycle 2")
        cert = t.scalar("select certification from projects where id = :p", p=pid)
        check(cert["name"] == "Alice Applicant" and cert["version"] == 2 and cert["email"] == w.u["alice"].email, "certified again, by name, for version 2")
        ev = t.owner.connect().execute(text("select payload from activity where project_id = :p and event = 'application.resubmitted'"), {"p": pid}).one()[0]
        check(ev["version"] == 2 and ev["answers"] == 1 and ev["files_changed"] is False and ev["certified_by"] == "Alice Applicant", "the log says version 2, one answer, no file changed")
        check(alice.post(f"{base}/{pid}/resubmit", json={"certify": True, "name": "Alice Applicant"}).status_code == 409, "a second resubmit: 409")
        check(alice.put(f"{base}/{pid}/comments/{c1['id']}/answer", json={"body": "late"}).status_code == 409, "no more answers once sent: 409")
        t.jobs._run(t.queued[-1], w.id, lambda session, job: None)
        check(t.scalar("select state from projects where id = :p", p=pid) == "intake", "the worker moves it to intake")

        print("round two")
        r = admin.post(f"/projects/{pid}/intake/accept")
        check(r.status_code == 200 and t.scalar("select state from projects where id = :p", p=pid) == "in_review", "accepted into review again")
        info = rev.get(f"/projects/{pid}/rounds/open").json()
        check(info["round"] == 2 and info["can_release"] and not info["released"], "it is round 2")
        flow = admin.get(f"/projects/{pid}/workflow").json()
        check(flow["status"] == "running" and flow["version_id"] == t.scalar("select id from versions where project_id = :p and number = 2", p=pid), "a workflow runs on version 2")
        c3 = rev.post(f"/projects/{pid}/comments", json={"body": "The scale on S-4 is still missing."})
        check(c3.status_code == 201 and c3.json()["round"] == 2, "a new comment belongs to round 2")
        check(lead.post(f"/projects/{pid}/rounds/release", json={"force": True}).status_code == 201 and [x["round"] for x in rev.get(f"/projects/{pid}/rounds").json()] == [1, 2],
              "round 2 is released; two rounds are on record")

        print("returned at intake")
        app2 = t.draft(w)
        t.documents(w, app2)
        p2 = app2["id"]
        n = len(t.queued)
        assert t.submit(alice, w, p2).status_code == 200
        to_intake(w, p2, n)
        assert admin.post(f"/projects/{p2}/intake/return", json={"message": "The foundation plan is the wrong sheet size."}).status_code == 200
        check(alice.post(f"{base}/{p2}/resubmit", json={"certify": True, "name": "Alice"}).status_code == 409, "resubmitting before starting corrections: 409")
        r = alice.post(f"{base}/{p2}/corrections/start")
        check(r.status_code == 200 and r.json()["state"] == "returned" and len(r.json()["versions"]) == 2, "a returned application can start corrections too")
        check(alice.post(f"{base}/{p2}/resubmit", json={"certify": True, "name": "Alice"}).status_code == 422, "nothing changed and nothing answered: 422")
        files = {f["slot"]: f for f in r.json()["files"]}
        slot = next(iter(files))
        check(alice.delete(f"/files/{files[slot]['id']}", headers={"X-Jurisdiction": w.slug}).status_code == 204, "she removes the old file from the new version")
        check(t.scalar("select count(*) from files where sha256 = :h and version_id in (select id from versions where project_id = :p and number = 1)", h=files[slot]["sha256"], p=p2) == 1,
              "version 1's copy is untouched")
        check(alice.post(f"{base}/{p2}/resubmit", json={"certify": True, "name": "Alice"}).status_code == 422, "a required document is missing now: 422")
        t.wait(t.upload(w, p2, slot, other_pdf("A")))
        r = alice.post(f"{base}/{p2}/resubmit", json={"certify": True, "name": "Alice"})
        check(r.status_code == 200 and r.json()["state"] == "processing", "with the file replaced it goes")
        ev = t.owner.connect().execute(text("select payload from activity where project_id = :p and event = 'application.resubmitted'"), {"p": p2}).one()[0]
        check(ev["files_changed"] is True and ev["answers"] == 0, "the log says a file changed")
        check(t.scalar("select count(*) from outbox where payload->>'template' = 'application_submitted' and payload->'context'->>'link' like :l", l=f"%/{p2}") == 2, "she was emailed on each submit")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
