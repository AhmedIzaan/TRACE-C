"""T7.5 checks: approval and the stamped copy (`app/approval.py`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test57_approval.py

Alice's application with a real three-page drawing set (page 1 crowded in its bottom-left corner), a soils report and a design file, accepted into review.
1. Only a lead or admin approves. It is refused while a person's step of the workflow is open (each discipline must pass) and while a comment is unsent; the check says why.
2. Approving stamps a copy of the drawing set only: every page has APPROVED, the county, the record number, the date and the approver, in the corner with the least on it
   (not on page 1's crowded corner); the original stored object is byte for byte the same; the reports are not stamped.
3. The state is approved and the record is locked: decisions, comments, a new version and a second approval are refused (409).
4. The approval is recorded and logged; the applicant is emailed and can read it and download the stamped file; before approval and for another account there is nothing (404).
"""
import hashlib
import sys
import uuid
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf  # noqa: E402
from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import approval, states, storage, workflow  # noqa: E402

check = t.check
workflow.dispatch = lambda jid, ids: None
CROWD = pymupdf.Rect(20, 1100, 420, 1135)         # page 1's bottom-left corner of a 1728 x 1152 sheet


def drawing_set():
    doc = pymupdf.open()
    for n, rotation in enumerate((0, 90, 180, 270)):
        page = doc.new_page(width=1728, height=1152)
        page.insert_text((72, 72), f"S-0{n + 1} FOUNDATION PLAN", fontsize=24)
        page.set_rotation(rotation)
        if n == 0:
            for k in range(30):          # a dense strip of text and lines in the bottom-left corner
                page.insert_text((CROWD.x0 + 4, CROWD.y0 + 12 + (k % 3) * 10), "NOTES NOTES NOTES NOTES NOTES NOTES NOTES NOTES", fontsize=8)
            page.draw_rect(CROWD, color=(0, 0, 0), width=2)
    return doc.tobytes()


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        admin, alice, bob = w.admin, w.alice, w.bob
        lead_u, rev_u = authkit.new_user(t.owner, "lead", name="Lena Lead"), authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, lead_u, w.id, "review_lead")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        lead, rev = lead_u.client(w.slug), rev_u.client(w.slug)
        base = f"/portal/{w.slug}/applications"

        app = t.draft(w)
        sets = {}
        for slot in t.required(app):
            data = drawing_set() if slot == "drawings" else t.pdf()
            sets[slot] = data
            t.wait(t.upload(w, app["id"], slot, data))
        pid = app["id"]
        n = len(t.queued)
        assert t.submit(alice, w, pid).status_code == 200
        t.jobs._run(t.queued[n], w.id, lambda session, job: None)
        assert admin.post(f"/projects/{pid}/intake/accept").status_code == 200
        record = t.scalar("select record_number from projects where id = :p", p=pid)
        check(alice.get(f"{base}/{pid}/approval").json() is None and alice.get(f"{base}/{pid}/approval/files/0").status_code == 404, "before approval the applicant has nothing: null and 404")

        print("who and when")
        check(rev.post(f"/projects/{pid}/approve").status_code == 403, "a reviewer cannot approve")
        check(alice.post(f"/projects/{pid}/approve").status_code in (403, 404), "nor the applicant")
        r = lead.post(f"/projects/{pid}/approve")
        check(r.status_code == 409 and "Review the findings" in str(r.json()["detail"]["problems"]), "an open person's step: 409, named")
        check(rev.get(f"/projects/{pid}/approval/check").json()["problems"], "the check says the same")
        run = admin.get(f"/projects/{pid}/workflow").json()
        with t.owner.begin() as c:       # the checks have run; the person's step is the reviewer's turn
            c.execute(text("update step_runs set status = 'done' where kind = 'agent' and run_id = :r"), {"r": run["id"]})
            c.execute(text("update step_runs set status = 'waiting' where kind = 'human' and run_id = :r"), {"r": run["id"]})
        step = next(s["id"] for s in run["steps"] if s["kind"] == "human")
        assert admin.post(f"/projects/{pid}/workflow/steps/{step}/complete").status_code == 200
        note = rev.post(f"/projects/{pid}/comments", json={"body": "Add the scale."}).json()
        r = lead.post(f"/projects/{pid}/approve")
        check(r.status_code == 409 and any("not been sent" in p for p in r.json()["detail"]["problems"]), "a comment not yet sent: 409")
        assert rev.delete(f"/comments/{note['id']}").status_code == 204
        check(lead.get(f"/projects/{pid}/approval/check").json()["problems"] == [], "with the step passed and the comment withdrawn, nothing stops it")

        print("approving")
        stamp_page = approval.stamp_page

        def omit_one_stamp(page, lines):
            return page.rect if page.number == 1 else stamp_page(page, lines)

        approval.stamp_page = omit_one_stamp
        try:
            r = lead.post(f"/projects/{pid}/approve")
            check(r.status_code == 422 and "Page 2" in r.json()["detail"], "a missing stamp blocks approval and names the page")
            check(lead.get(f"/projects/{pid}/approval").json() is None, "the failed stamp leaves no approval record")
        finally:
            approval.stamp_page = stamp_page
        before_objects = t.scalar("select count(distinct object_key) from files where project_id = :p", p=pid)
        r = lead.post(f"/projects/{pid}/approve")
        check(r.status_code == 201 and r.json()["approved_by_name"] == "Lena Lead" and len(r.json()["files"]) == 1 and r.json()["files"][0]["pages"] == 4, "approved: one stamped file of four pages (the drawing set only)")
        check(t.scalar("select state from projects where id = :p", p=pid) == "approved", "the state is approved")
        row = t.owner.connect().execute(text("select stamp, files, approved_by from approvals where project_id = :p"), {"p": pid}).one()
        check(row.approved_by == lead_u.id and row.stamp["date"] == date.today().isoformat() and len(row.files) == 1, "the approval is recorded")
        copy = row.files[0]
        stamped = storage.get(copy["key"])
        doc = pymupdf.open(stream=stamped, filetype="pdf")
        check(len(doc) == 4 and all("APPROVED" in p.get_text() for p in doc), "every page of the copy says APPROVED")
        check([page.rotation for page in doc] == [0, 90, 180, 270], "the copy preserves all four page rotations")
        for page in doc:
            stamp = page.search_for("Record " + record)
            check(len(stamp) == 1 and page.rect.contains(stamp[0] * page.rotation_matrix),
                  f"page {page.number + 1}: the stamp is inside the displayed sheet")
        page_text = doc[0].get_text()
        check("Submit County" in page_text and record in page_text and date.today().isoformat() in page_text and "Lena Lead" in page_text,
              "with the county, the record number, the date and the approver")
        hit = doc[0].search_for("APPROVED")[0]
        check(not hit.intersects(CROWD), f"page 1's stamp is not on the crowded corner ({hit})")
        orig_key = t.scalar("select object_key from files where project_id = :p and slot = 'drawings'", p=pid)
        check(storage.get(orig_key) == sets["drawings"] and hashlib.sha256(storage.get(orig_key)).hexdigest() == copy["original_sha256"] and copy["sha256"] != copy["original_sha256"],
              "the original stored object is byte for byte the same; the copy is a different file")
        check(t.scalar("select count(distinct object_key) from files where project_id = :p", p=pid) == before_objects, "no stored original was replaced")
        reports = [s for s in t.required(app) if s != "drawings"]
        check(all(storage.get(t.scalar("select object_key from files where project_id = :p and slot = :s", p=pid, s=s)) == sets[s] for s in reports), "the reports were not touched")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'application.approved'", p=pid) == 1, "application.approved is logged")
        check(t.scalar("select count(*) from outbox where payload->>'template' = 'application_approved' and payload->'context'->>'link' like :l", l=f"%/{pid}") == 1, "the applicant is emailed once")
        check(not states.can_move("approved", "in_review") and not states.can_move("approved", "corrections_sent"), "no state follows approved")

        print("locked")
        fid = str(uuid.uuid4())
        with t.owner.begin() as c:
            c.execute(text("insert into findings (id, jurisdiction_id, project_id, version_id, agent, agent_version, kind, severity, discipline, sentence, evidence, fingerprint, status, info, created_at) "
                           "select :f, jurisdiction_id, project_id, id, 'ag', '1', 't.k', 'info', 'structural', 'a finding', '[]', 'fp', 'suggested', '{}', now() from versions where project_id = :p limit 1"), {"f": fid, "p": pid})
        check(rev.post(f"/findings/{fid}/decision", json={"decision": "confirmed"}).status_code == 409, "no decisions on findings")
        check(rev.post(f"/projects/{pid}/comments", json={"body": "Too late."}).status_code == 409, "no new comments")
        check(admin.post(f"/projects/{pid}/versions").status_code == 409, "no new version")
        check(lead.post(f"/projects/{pid}/approve").status_code == 409, "no second approval")
        check(lead.post(f"/projects/{pid}/rounds/release", json={"force": True}).status_code == 409, "no release")

        print("reading it")
        got = alice.get(f"{base}/{pid}/approval").json()
        check(got["files"][0]["name"] == "set.pdf" and got["stamp"]["date"] == date.today().isoformat() and "key" not in str(got), "the applicant reads the approval, without storage keys")
        r = alice.get(f"{base}/{pid}/approval/files/0")
        check(r.status_code == 200 and r.content.startswith(b"%PDF") and r.headers["content-type"] == "application/pdf" and "approved" in r.headers["content-disposition"], "and downloads the stamped PDF")
        check(pymupdf.open(stream=r.content, filetype="pdf")[0].search_for("APPROVED"), "which carries the stamp")
        check(alice.get(f"{base}/{pid}/approval/files/9").status_code == 404, "a file that is not there: 404")
        check(bob.get(f"{base}/{pid}/approval").status_code == 404 and bob.get(f"{base}/{pid}/approval/files/0").status_code == 404, "another account: 404")
        check(rev.get(f"/projects/{pid}/approval/files/0").content == r.content and rev.get(f"/projects/{pid}/approval").json()["approved_by_name"] == "Lena Lead", "staff read the same")
    finally:
        storage.delete_prefix(f"stamped/{app['id']}/")
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
