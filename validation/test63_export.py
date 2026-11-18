"""T10.3 checks: the county's data out (`app/data_export.py`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test63_export.py

Alice's application sent through one round (a comment, an internal note, a marked-up comment, her answer), plus a second application whose name tries to be a spreadsheet formula.
1. The three CSVs: headers and rows, a byte-order mark, no user ids; a cell starting with = is neutralised; the internal note is in the comments export (it is the county's own record).
2. The ZIP of one application: its files (every version, by slot), comments, activity, decisions, findings, application.json, the corrections report and (when approved) the stamped copy;
   the file bytes are the originals.
3. Only a lead or admin exports; the applicant and an outsider cannot; each export is logged.
"""
import csv
import io
import sys
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import storage, workflow  # noqa: E402

check = t.check
workflow.dispatch = lambda jid, ids: None


def rows(response):
    body = response.content.decode("utf-8")
    assert body.startswith("﻿"), "byte-order mark"
    return list(csv.reader(io.StringIO(body.lstrip("﻿"))))


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    pid = None
    try:
        admin, alice, bob = w.admin, w.alice, w.bob
        lead_u, rev_u = authkit.new_user(t.owner, "lead", name="Lena Lead"), authkit.new_user(t.owner, "rev", name="Rex Reviewer")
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
        c1 = rev.post(f"/projects/{pid}/comments", json={"body": "Add the drawing scale."}).json()
        rev.post(f"/projects/{pid}/comments", json={"kind": "note", "body": "Engineer, call before release."})
        assert lead.post(f"/projects/{pid}/rounds/release", json={"force": True}).status_code == 201
        assert alice.post(f"{base}/{pid}/corrections/start").status_code == 200
        assert alice.put(f"{base}/{pid}/comments/{c1['id']}/answer", json={"body": "Added to S-2."}).status_code == 200
        other = admin.post("/projects", json={"name": "=HYPERLINK(\"http://x\",\"y\")", "jurisdiction": "x"}).json()["id"]

        print("the CSVs")
        r = lead.get("/export/applications.csv")
        check(r.status_code == 200 and r.headers["content-type"].startswith("text/csv") and "attachment" in r.headers["content-disposition"], "applications.csv: 200, CSV, a download")
        apps = rows(r)
        head = apps[0]
        mine = next(x for x in apps[1:] if x[0] and x[0] == t.scalar("select record_number from projects where id = :p", p=pid))
        d = dict(zip(head, mine))
        check(d["state"] == "corrections_sent" and d["rounds"] == "1" and d["comments_sent"] == "1" and d["versions"] == "2" and d["permit_type"] == "house", f"the application's row: state, rounds, comments sent, versions ({d})")
        check(any(x[head.index("name")].startswith("'=HYPERLINK") for x in apps[1:]), "a name that starts with = is neutralised with an apostrophe")
        cm = rows(lead.get("/export/comments.csv"))
        by = {x[cm[0].index("wording")]: dict(zip(cm[0], x)) for x in cm[1:]}
        check(by["Add the drawing scale."]["sent_at"] and by["Add the drawing scale."]["applicant_answer"] == "Added to S-2." and by["Add the drawing scale."]["author"] == "Rex Reviewer", "the comment: sent, with the applicant's answer and its author")
        check(by["Engineer, call before release."]["kind"] == "note" and by["Engineer, call before release."]["sent_at"] == "", "the internal note is in the county's export, never sent")
        tm = rows(lead.get("/export/timings.csv"))
        events = [x[tm[0].index("event")] for x in tm[1:]]
        check({"application.submitted", "application.state_changed", "round.released"} <= set(events), "timings: submission, state changes, the release")
        whole = "".join(lead.get(u).text for u in ("/export/applications.csv", "/export/comments.csv", "/export/timings.csv"))
        check(lead_u.id not in whole and rev_u.id not in whole and w.u["alice"].id not in whole, "no user ids in the CSVs")

        print("the ZIP")
        r = lead.get(f"/projects/{pid}/export.zip")
        check(r.status_code == 200 and r.headers["content-type"] == "application/zip", "the ZIP downloads")
        z = zipfile.ZipFile(io.BytesIO(r.content))
        names = z.namelist()
        check({"comments.csv", "activity.csv", "finding_decisions.csv", "findings.csv", "application.json"} <= set(names) and any(n.startswith("files/v1/drawings/") for n in names) and any(n.startswith("files/v2/") for n in names),
              f"files by version and slot, comments, activity, decisions, findings and the application ({sorted(names)[:8]}...)")
        check("corrections_report_round_1.pdf" in names and z.read("corrections_report_round_1.pdf").startswith(b"%PDF"), "the corrections report of the round")
        original = storage.get(t.scalar("select object_key from files where project_id = :p and slot = 'drawings' limit 1", p=pid))
        check(z.read(next(n for n in names if n.startswith("files/v1/drawings/"))) == original, "the file bytes are the originals")
        check("Engineer, call before release." in z.read("comments.csv").decode() and "application.submitted" in z.read("activity.csv").decode(), "comments (with the note) and the activity are in it")
        check(b'"record_number"' in z.read("application.json"), "application.json describes the application")

        print("who and the log")
        check(admin.get("/export/applications.csv").status_code == 200, "a county admin exports")
        for u in ("/export/applications.csv", "/export/comments.csv", "/export/timings.csv", f"/projects/{pid}/export.zip"):
            check(rev.get(u).status_code == 403, f"a reviewer cannot: {u.split('/')[-1]}")
            check(alice.get(u).status_code in (403, 404) and bob.get(u).status_code in (403, 404), f"the applicant and an outsider cannot: {u.split('/')[-1]}")
        check(t.scalar("select count(*) from activity where event = 'export.created' and jurisdiction_id = :j", j=w.id) >= 8, "each export is logged")
    finally:
        if pid:
            storage.delete_prefix(f"reports/{pid}/")
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
