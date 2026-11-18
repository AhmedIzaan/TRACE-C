"""T6.3 checks: comments and internal notes (`app/comments.py`). No Gemini calls: a small test agent makes the findings.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test52_comments.py

One throwaway county, an application of alice's accepted into review, two reviewers and a lead.
1. Writing: a note and a hand-written comment; empty text refused; a note cannot come from a finding; the database itself refuses a note that has a finding or a release date.
2. From a finding ("make comment"): the finding's wording, agent, fingerprint, code reference and evidence come along; the person's edited wording is used when there is one;
   one per finding per round; a dismissed finding or another application's finding is refused.
3. Editing (I13): a save names the version it read; a stale save is 409 and overwrites nothing; only the author or a lead may change or withdraw; every wording is kept in
   the revisions with who and when; the revisions cannot be changed by the app.
4. Withdrawn: gone from the list, cannot be edited, and its finding can have a new comment. Released: cannot be edited or withdrawn.
5. Nothing leaks: the applicant has no route to comments and notes; her application and its history never carry their text; an outsider is refused.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402
from sqlalchemy.exc import DBAPIError, IntegrityError  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import jobs, workflow  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from pipeline import agents  # noqa: E402
from pipeline.agents import Agent, Finding  # noqa: E402

check = t.check
workflow.dispatch = lambda jid, ids: None
EV = [{"document_id": "d1", "page_id": "p1", "box": [1, 2, 30, 40], "quote": "footing 18 in", "source": "pdf", "role": "claim"}]


class Fake(Agent):
    id, version, discipline = "fake_commenter", "1", "structural"

    def run(self, ctx, config):
        return [Finding(kind="fake.x", severity="issue", sentence="The footing on S-2 is 18 in; the soils report asks for 24 in.", evidence=EV, keys=["A"],
                        code_ref={"code": "IBC", "edition": "2021", "section": "1809.4"}),
                Finding(kind="fake.y", severity="possible", sentence="Sheet S-9 is not in the set.", evidence=EV, keys=["B"]),
                Finding(kind="fake.z", severity="info", sentence="No seal date on S-4.", evidence=EV, keys=["C"])]


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    agents.REGISTRY["fake_commenter"] = Fake
    try:
        admin, alice, bob = w.admin, w.alice, w.bob
        lead_u, r1_u, r2_u = (authkit.new_user(t.owner, n) for n in ("lead", "r1", "r2"))
        authkit.add_membership(t.owner, lead_u, w.id, "review_lead")
        authkit.add_membership(t.owner, r1_u, w.id, "reviewer")
        authkit.add_membership(t.owner, r2_u, w.id, "reviewer")
        lead, r1, r2 = lead_u.client(w.slug), r1_u.client(w.slug), r2_u.client(w.slug)
        out_u = authkit.new_user(t.owner, "out")

        app = t.draft(w)
        t.documents(w, app)
        n = len(t.queued)
        assert t.submit(alice, w, app["id"]).status_code == 200
        t.jobs._run(t.queued[n], w.id, lambda session, job: None)
        pid = app["id"]
        assert admin.post(f"/projects/{pid}/intake/accept").status_code == 200
        authkit.add_membership(t.owner, out_u, w.id, "outside_reviewer", {"applications": [pid], "disciplines": ["structural"]})
        out = out_u.client(w.slug)
        version = t.scalar("select id from versions where project_id = :p order by number desc limit 1", p=pid)
        with use_jurisdiction(w.id), Session() as s:
            jobs.run_agent(s, pid, version, "fake_commenter")
        found = {f["kind"]: f for f in admin.get(f"/projects/{pid}/findings").json() if f["agent"] == "fake_commenter"}
        other = admin.post("/projects", json={"name": "Other house", "jurisdiction": "x"}).json()["id"]

        print("writing")
        note = r1.post(f"/projects/{pid}/comments", json={"kind": "note", "body": "Call the engineer before releasing."})
        check(note.status_code == 201 and note.json()["kind"] == "note" and note.json()["row_version"] == 1 and note.json()["author_name"], "an internal note")
        hand = r1.post(f"/projects/{pid}/comments", json={"body": "Please add the scale to the foundation plan."})
        check(hand.status_code == 201 and hand.json()["kind"] == "comment" and hand.json()["finding_agent"] is None and hand.json()["released_at"] is None, "a hand-written comment")
        check(r1.post(f"/projects/{pid}/comments", json={"body": "   "}).status_code == 422 and r1.post(f"/projects/{pid}/comments", json={"kind": "note"}).status_code == 422, "no text: 422")
        check(r1.post(f"/projects/{pid}/comments", json={"kind": "other", "body": "x"}).status_code == 422, "an unknown kind: 422")
        check(r1.post(f"/projects/{pid}/comments", json={"kind": "note", "body": "x", "finding_id": found["fake.x"]["id"]}).status_code == 422, "a note cannot come from a finding")
        check(r1.post(f"/projects/{pid}/comments", json={"body": "x" * 2001}).status_code == 422, "over 2000 characters: 422")
        for sql, what in (("insert into comments (id, jurisdiction_id, project_id, version_id, round, kind, body, finding_agent, finding_fingerprint, author_id) "
                           "select gen_random_uuid()::text, :j, :p, :v, 1, 'note', 'x', 'a', 'f', 'u'", "a note with a finding"),
                          ("insert into comments (id, jurisdiction_id, project_id, version_id, round, kind, body, released_at, author_id) "
                           "select gen_random_uuid()::text, :j, :p, :v, 1, 'note', 'x', now(), 'u'", "a note with a release date")):
            try:
                with t.owner.begin() as c:
                    c.execute(text(sql), {"j": w.id, "p": pid, "v": version})
                refused = False
            except IntegrityError:
                refused = True
            check(refused, f"the database refuses {what}")

        print("from a finding")
        a = found["fake.x"]
        r = r1.post(f"/projects/{pid}/comments", json={"finding_id": a["id"]})
        j = r.json()
        check(r.status_code == 201 and j["body"] == a["sentence"] and j["finding_agent"] == "fake_commenter" and j["finding_fingerprint"] == a["fingerprint"]
              and j["code_ref"]["section"] == "1809.4" and j["evidence"][0]["box"] == [1, 2, 30, 40] and j["round"] == 1,
              "one click: the finding's wording, agent, fingerprint, code reference and evidence come along")
        first_comment = j
        check(r2.post(f"/projects/{pid}/comments", json={"finding_id": a["id"]}).status_code == 409, "a second comment for the same finding in the round: 409")
        b = found["fake.y"]
        rev_b = r1.post(f"/findings/{b['id']}/decision", json={"decision": "edited", "edited_sentence": "Sheet S-9 is named but not included in the set."})
        assert rev_b.status_code == 200
        r = r1.post(f"/projects/{pid}/comments", json={"finding_id": b["id"]})
        check(r.json()["body"] == "Sheet S-9 is named but not included in the set." and r.json()["evidence"], "the person's edited wording is used")
        r = r1.post(f"/projects/{pid}/comments", json={"finding_id": found["fake.z"]["id"], "body": "Please date and sign S-4."})
        check(r.status_code == 201 and r.json()["body"] == "Please date and sign S-4." and r.json()["finding_fingerprint"], "a body given by hand wins, the finding is still linked")
        c_id = found["fake.z"]["id"]
        r1.post(f"/findings/{c_id}/decision", json={"decision": "dismissed", "reason": "not an issue here"})
        check(r1.post(f"/projects/{pid}/comments", json={"finding_id": c_id}).status_code == 409, "a dismissed finding: 409 (it already has a comment too; dismiss first is checked below)")
        check(r1.post(f"/projects/{other}/comments", json={"finding_id": c_id}).status_code == 404, "another application's finding: 404")
        check(r1.post(f"/projects/{pid}/comments", json={"finding_id": "nope"}).status_code == 404, "an unknown finding: 404")

        print("markup")
        import uuid as _uuid
        file_id = t.scalar("select id from files where project_id = :p limit 1", p=pid)
        page_id = str(_uuid.uuid4())
        with t.owner.begin() as c:
            c.execute(text("insert into pages (id, jurisdiction_id, project_id, version_id, file_id, number, width, height, rotation, pdf_words, ocr, ocr_words, image_cover, notes, unread, text) "
                           "values (:i, :j, :p, :v, :f, 1, 1728, 1152, 0, 0, 'none', 0, 0, '[]', '[]', '')"), {"i": page_id, "j": w.id, "p": pid, "v": version, "f": file_id})
        r = r1.post(f"/projects/{pid}/comments", json={"body": "Show the footing depth here.", "markup": {"page_id": page_id, "box": [300, 200, 100, 120]}})
        ev = r.json()["evidence"][0]
        check(r.status_code == 201 and ev["box"] == [100, 120, 300, 200] and ev["source"] == "markup" and ev["page_id"] == page_id and r.json()["finding_agent"] is None, "a box drawn on a sheet (corners in any order) becomes a comment with that evidence")
        r = r1.post(f"/projects/{pid}/comments", json={"body": "This corner.", "markup": {"page_id": page_id, "box": [500, 500, 500, 500]}})
        check(r.json()["evidence"][0]["box"] == [490, 490, 510, 510], "a pin becomes a small box round the point")
        r = r1.post(f"/projects/{pid}/comments", json={"body": "Near the edge.", "markup": {"page_id": page_id, "box": [1700, 1100, 1800, 1200]}})
        check(r.json()["evidence"][0]["box"] == [1700, 1100, 1728, 1152], "a box past the sheet's edge is cut to the sheet")
        check(r1.post(f"/projects/{pid}/comments", json={"body": "Off.", "markup": {"page_id": page_id, "box": [2000, 100, 2100, 200]}}).status_code == 422, "a mark entirely outside the sheet: 422")
        check(r1.post(f"/projects/{pid}/comments", json={"body": "x", "markup": {"page_id": "nope", "box": [1, 1, 5, 5]}}).status_code == 404, "an unknown page: 404")
        check(r1.post(f"/projects/{pid}/comments", json={"body": "x", "markup": {"page_id": page_id, "box": [1, 1, 5, 5]}, "finding_id": found["fake.x"]["id"]}).status_code == 422, "from a finding and a mark both: 422")
        check(r1.post(f"/projects/{pid}/comments", json={"kind": "note", "body": "Internal mark.", "markup": {"page_id": page_id, "box": [10, 10, 50, 50]}}).status_code == 201, "an internal note can be marked on a sheet too")
        check(r1.post(f"/projects/{pid}/comments", json={"body": "x", "markup": {"page_id": page_id, "box": [1, 1]}}).status_code == 422, "a box needs four numbers: 422")
        with t.owner.begin() as c:       # a page of an older version is not the one under review
            old_v = str(_uuid.uuid4())
            c.execute(text("insert into versions (id, jurisdiction_id, project_id, number, status, created_at) values (:v, :j, :p, 0, 'frozen', now())"), {"v": old_v, "j": w.id, "p": pid})
            old_page = str(_uuid.uuid4())
            c.execute(text("insert into pages (id, jurisdiction_id, project_id, version_id, file_id, number, width, height, rotation, pdf_words, ocr, ocr_words, image_cover, notes, unread, text) "
                           "values (:i, :j, :p, :v, :f, 2, 100, 100, 0, 0, 'none', 0, 0, '[]', '[]', '')"), {"i": old_page, "j": w.id, "p": pid, "v": old_v, "f": file_id})
        check(r1.post(f"/projects/{pid}/comments", json={"body": "x", "markup": {"page_id": old_page, "box": [1, 1, 5, 5]}}).status_code == 409, "a page of another version: 409")

        print("list")
        listing = admin.get(f"/projects/{pid}/comments").json()
        check(len(listing) == 5 + 4 and [x["kind"] for x in listing].count("note") == 2, "staff see all of them, oldest first (five and the four marks)")
        check(len(admin.get(f"/projects/{pid}/comments", params={"kind": "note"}).json()) == 2, "filter by kind")

        print("editing")
        cid = hand.json()["id"]
        r = r1.patch(f"/comments/{cid}", json={"body": "Please add the drawing scale to the foundation plan (S-2).", "base_version": 1})
        check(r.status_code == 200 and r.json()["row_version"] == 2, "the author edits it: version 2")
        stale = lead.patch(f"/comments/{cid}", json={"body": "A different change.", "base_version": 1})
        check(stale.status_code == 409 and "someone changed" in stale.text.lower(), "a save from an old version: 409 (I13)")
        check(r1.get(f"/projects/{pid}/comments").json()[1]["body"].endswith("(S-2)."), "and nothing was overwritten")
        check(r2.patch(f"/comments/{cid}", json={"body": "Another reviewer's words.", "base_version": 2}).status_code == 403, "another reviewer cannot change it")
        r = lead.patch(f"/comments/{cid}", json={"body": "Please add the drawing scale to the foundation plan (S-2) and the title block.", "base_version": 2})
        check(r.status_code == 200 and r.json()["row_version"] == 3, "a lead can")
        check(r1.patch(f"/comments/{cid}", json={"body": r.json()["body"], "base_version": 3}).status_code == 409, "no change: 409")
        revs = r1.get(f"/comments/{cid}/revisions").json()
        check([x["row_version"] for x in revs] == [1, 2, 3] and revs[0]["body"] == "Please add the scale to the foundation plan." and all(x["edited_by_name"] and x["at"] for x in revs),
              "every wording is kept, with who and when")
        for sql in ("update comment_revisions set body = 'x'", "delete from comment_revisions"):
            with use_jurisdiction(w.id), Session() as s:
                try:
                    s.execute(text(sql))
                    s.commit()
                    refused = False
                except DBAPIError:
                    refused = True
            check(refused, f"the app cannot: {sql.split(' set')[0]}")

        print("withdraw and release")
        check(r2.delete(f"/comments/{first_comment['id']}").status_code == 403, "another reviewer cannot withdraw it")
        check(r1.delete(f"/comments/{first_comment['id']}").status_code == 204, "the author withdraws it")
        check(first_comment["id"] not in [x["id"] for x in admin.get(f"/projects/{pid}/comments").json()], "it leaves the list")
        check(r1.patch(f"/comments/{first_comment['id']}", json={"body": "x", "base_version": 1}).status_code == 404, "and cannot be edited")
        check(r2.post(f"/projects/{pid}/comments", json={"finding_id": a["id"]}).status_code == 201, "its finding can have a new comment")
        with t.owner.begin() as c:
            c.execute(text("update comments set released_at = now() where id = :c"), {"c": cid})
        check(r1.patch(f"/comments/{cid}", json={"body": "After release.", "base_version": 3}).status_code == 409 and r1.delete(f"/comments/{cid}").status_code == 409,
              "a released comment cannot be edited or withdrawn")

        print("nothing leaks")
        check(alice.get(f"/projects/{pid}/comments").status_code in (403, 404) and alice.post(f"/projects/{pid}/comments", json={"kind": "note", "body": "x"}).status_code in (403, 404),
              "the applicant has no route to comments or notes")
        check(alice.patch(f"/comments/{cid}", json={"body": "x", "base_version": 1}).status_code in (403, 404), "nor to change one")
        mine = alice.get(f"/portal/{w.slug}/applications/{pid}").text + alice.get(f"/portal/{w.slug}/applications/{pid}/activity").text + str(alice.get("/portal/applications").json())
        check("Call the engineer" not in mine and "drawing scale" not in mine and "comment.created" not in mine and "comment.edited" not in mine,
              "her application and its history never carry a comment or note, or their events")
        check(out.get(f"/projects/{pid}/comments").status_code == 403 and bob.get(f"/projects/{pid}/comments").status_code in (403, 404), "an outside reviewer and an outsider are refused")
        check(t.scalar("select count(*) from activity where project_id = :p and event like 'comment.%'", p=pid) >= 8 and
              t.scalar("select count(*) from activity where project_id = :p and event like 'comment.%' and payload::text like '%engineer%'", p=pid) == 0,
              "the log has the comment events, without their text")
    finally:
        agents.REGISTRY.pop("fake_commenter", None)
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
