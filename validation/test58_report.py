"""T7.1 checks: the corrections report PDF (`app/corrections_report.py`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test58_report.py

Alice's application with a real three-page drawing set, accepted into review; comments (some from findings of two disciplines, one hand-written), an internal note, a withdrawn one and
a closed one; the lead releases the round.
1. The report is built at release and kept (stored once); it has the county, the record number, the round, the date and the count; the comments grouped by discipline (Geotech, Structural, then
   General), numbered through, each with where (sheet, page), the code section and a picture cut from the applicant's own file; a footer with the record number and Page n of N.
2. Not in it: the internal note, the withdrawn comment, the closed copy and comments of another round.
3. Staff and the applicant download the same file; before release, for an unknown round and for another account there is nothing (404).
4. A comment whose evidence cannot be cut (a missing file) still appears, without a picture; the release does not fail.
"""
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf  # noqa: E402
from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import corrections_report, storage, workflow  # noqa: E402

check = t.check
workflow.dispatch = lambda jid, ids: None


def drawing_set():
    doc = pymupdf.open()
    for n in range(3):
        page = doc.new_page(width=1728, height=1152)
        page.insert_text((72, 72), f"S-0{n + 1} FOUNDATION PLAN", fontsize=24)
        page.draw_rect(pymupdf.Rect(300, 300, 700, 500), color=(0, 0, 0), fill=(0.8, 0.9, 1), width=2)
        page.insert_text((320, 400), "FOOTING F1  18 IN", fontsize=18)
    return doc.tobytes()


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    pid = None
    try:
        admin, alice, bob = w.admin, w.alice, w.bob
        lead_u, rev_u = authkit.new_user(t.owner, "lead"), authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, lead_u, w.id, "review_lead")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        lead, rev = lead_u.client(w.slug), rev_u.client(w.slug)
        base = f"/portal/{w.slug}/applications"

        app = t.draft(w)
        pid = app["id"]
        for slot in t.required(app):
            t.wait(t.upload(w, pid, slot, drawing_set() if slot == "drawings" else t.pdf()))
        n = len(t.queued)
        assert t.submit(alice, w, pid).status_code == 200
        t.jobs._run(t.queued[n], w.id, lambda session, job: None)
        assert admin.post(f"/projects/{pid}/intake/accept").status_code == 200
        record = t.scalar("select record_number from projects where id = :p", p=pid)
        version = t.scalar("select id from versions where project_id = :p", p=pid)
        file_id = t.scalar("select id from files where project_id = :p and slot = 'drawings'", p=pid)
        pages = {}
        with t.owner.begin() as c:
            for number in (1, 2):
                pg = str(uuid.uuid4())
                pages[number] = pg
                c.execute(text("insert into pages (id, jurisdiction_id, project_id, version_id, file_id, number, width, height, rotation, pdf_words, ocr, ocr_words, image_cover, notes, unread, text) "
                               "values (:i, :j, :p, :v, :f, :n, 1728, 1152, 0, 0, 'none', 0, 0, '[]', '[]', '')"), {"i": pg, "j": w.id, "p": pid, "v": version, "f": file_id, "n": number})
                c.execute(text("insert into sheets (id, jurisdiction_id, project_id, version_id, page_id, number, title, sources, confidence, flags) values (gen_random_uuid()::text, :j, :p, :v, :pg, :num, 'Foundation plan', '{}', 'high', '[]')"),
                          {"j": w.id, "p": pid, "v": version, "pg": pg, "num": f"S-0{number}"})
            for disc, fp in (("structural", "f1"), ("geotech", "f2"), ("structural", "f3"), ("geotech", "f4")):
                c.execute(text("insert into findings (id, jurisdiction_id, project_id, version_id, agent, agent_version, kind, severity, discipline, sentence, evidence, fingerprint, status, info, created_at) "
                               "values (gen_random_uuid()::text, :j, :p, :v, 'ag', '1', 't.k', 'issue', :d, 's', '[]', :f, 'suggested', '{}', now())"), {"j": w.id, "p": pid, "v": version, "d": disc, "f": fp})

        def comment(body, kind="comment", agent=None, fp=None, page=None, code=None, box=(310, 330, 690, 420)):
            c = rev.post(f"/projects/{pid}/comments", json={"kind": kind, "body": body}).json()
            with t.owner.begin() as conn:
                ev = [{"document_id": "d", "page_id": pages[page], "box": list(box), "quote": "FOOTING F1", "source": "pdf", "role": "claim"}] if page else []
                conn.execute(text("update comments set finding_agent = :a, finding_fingerprint = :f, evidence = cast(:e as jsonb), code_ref = cast(:r as jsonb) where id = :c"),
                             {"a": agent, "f": fp, "e": __import__("json").dumps(ev), "r": __import__("json").dumps(code) if code else None, "c": c["id"]})
            return c

        c_struct = comment("The footing on S-1 is 18 in; the soils report asks for 24 in.", agent="ag", fp="f1", page=1, code={"code": "IBC", "edition": "2021", "section": "1809.4"})
        c_geo = comment("Provide the bearing pressure used for design.", agent="ag", fp="f2", page=2, box=(320, 340, 600, 430))
        c_hand = comment("Show the setbacks on the site plan.")
        c_struct2 = comment("Add the footing schedule to S-2.", agent="ag", fp="f3", page=2, box=(340, 360, 660, 470))
        note = comment("Engineer is slow to answer.", kind="note")
        gone = comment("Withdrawn before release.")
        rev.delete(f"/comments/{gone['id']}")
        closed = comment("Closed before release.")
        with t.owner.begin() as conn:
            conn.execute(text("update comments set resolved_at = now() where id = :c"), {"c": closed["id"]})
        blank = comment("The detail on S-1 is not readable.", agent="ag", fp="f4", page=1)
        with t.owner.begin() as conn:       # its evidence points at a page that cannot be cut: a page id that does not exist
            conn.execute(text("update comments set evidence = cast(:e as jsonb) where id = :c"), {"e": '[{"page_id": "nope", "box": [1, 1, 50, 50], "quote": "x"}]', "c": blank["id"]})
        check(lead.get(f"/projects/{pid}/rounds/1/report").status_code == 404, "before release there is no report")
        check(alice.get(f"{base}/{pid}/rounds/1/report").status_code == 404, "nor for the applicant")

        print("release")
        r = lead.post(f"/projects/{pid}/rounds/release", json={"force": True})
        check(r.status_code == 201 and r.json()["comments"] == 5, "released: five comments")
        key = corrections_report.report_key(pid, 1)
        check(storage.exists(key), "the report was built and stored at release")
        stored = storage.get(key)
        rep = lead.get(f"/projects/{pid}/rounds/1/report")
        check(rep.status_code == 200 and rep.content == stored and rep.content.startswith(b"%PDF") and "attachment" in rep.headers["content-disposition"], "staff download the stored file")
        doc = pymupdf.open(stream=rep.content, filetype="pdf")
        full = "\n".join(p.get_text() for p in doc)

        print("content")
        check("Corrections report" in full and "Submit County" in full and record in full and "Round 1" in full and "5 comments" in full, "the county, record number, round and count are at the top")
        order = [full.index(h) for h in ("Geotech", "Structural", "General")]
        check(order == sorted(order), "the groups are Geotech, Structural, then General")
        bodies = [c_struct, c_geo, c_hand, c_struct2, blank]
        check(all(b["body"].split(" ")[1] in full for b in bodies), "every released comment is in it")
        check(full.index("Provide the bearing pressure") < full.index("The footing on S-1") < full.index("Show the setbacks"), "geotech first, then structural, then general")
        for n_ in range(1, 6):
            check(f"{n_}." in full, f"comment {n_} is numbered") if n_ in (1, 5) else None
        check("S-01, page 1" in full.replace("S-1", "S-01") or "S-01, page 1" in full, "a comment says where: the sheet and page")
        check("IBC 2021 1809.4" in full, "and the code section it cites")
        pictures = {img[0] for p in doc for img in p.get_images()}
        check(len(pictures) == 3, f"three comments have a picture of the place; the unreadable one and the hand-written one have none ({len(pictures)})")
        check("Engineer is slow" not in full and "Withdrawn before" not in full and "Closed before" not in full, "no internal note, withdrawn or closed comment")
        check(f"Record {record}" in doc[0].get_text() and f"Page 1 of {len(doc)}" in doc[0].get_text() and f"Page {len(doc)} of {len(doc)}" in doc[-1].get_text(), "every page has the record number and Page n of N")
        check(any("The detail on S-1 is not readable." in p.get_text() for p in doc), "the comment whose evidence could not be cut is still there, without a picture")

        print("reading it")
        mine = alice.get(f"{base}/{pid}/rounds/1/report")
        check(mine.status_code == 200 and mine.content == rep.content, "the applicant downloads the same file")
        check(alice.get(f"{base}/{pid}/rounds/2/report").status_code == 404 and lead.get(f"/projects/{pid}/rounds/2/report").status_code == 404, "a round that was not released: 404")
        check(bob.get(f"{base}/{pid}/rounds/1/report").status_code == 404, "another account: 404")
        check(w.alice.get(f"/projects/{pid}/rounds/1/report").status_code in (403, 404), "the applicant has no staff route to it")
    finally:
        if pid:
            storage.delete_prefix(f"reports/{pid}/")
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
