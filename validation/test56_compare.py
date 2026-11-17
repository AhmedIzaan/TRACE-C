"""T7.3 checks: what changed between two versions (`GET /projects/{id}/versions/compare?from=1&to=2`). No Gemini calls: files, pages and sheets are written directly.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test56_compare.py

Version 1 and version 2 of a staff-made application, each with a drawing set and a soils report; the drawing set changes, the report does not.
1. Files: the same hash is unchanged, another hash is changed, a file only in version 2 is added, one only in version 1 removed; a blocked file is left out.
2. Sheets (by number): the same page text (ignoring case and spacing) is unchanged; other text is changed, with what moved (title, revision, date) and how many words came and went;
   a sheet only in version 2 is added, only in version 1 removed; a sheet with no number is matched by file name and page.
3. A version whose sheets have not been read yet still compares its files (`sheets_ready` false). Same version twice, a missing version and the applicant are refused.
"""
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import test43_submit as t  # noqa: E402

check = t.check


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        admin, alice = w.admin, w.alice
        pid = admin.post("/projects", json={"name": "Compare house", "jurisdiction": "x"}).json()["id"]
        v1 = t.scalar("select id from versions where project_id = :p", p=pid)
        v2 = str(uuid.uuid4())
        with t.owner.begin() as c:
            c.execute(text("insert into versions (id, jurisdiction_id, project_id, number, status, created_at) values (:v, :j, :p, 2, 'frozen', now())"), {"v": v2, "j": w.id, "p": pid})
        ids = {}

        def add_file(version, slot, name, sha, pages=2, status="ok"):
            fid = str(uuid.uuid4())
            ids[(version, name)] = fid
            with t.owner.begin() as c:
                c.execute(text("insert into files (id, jurisdiction_id, project_id, version_id, slot, name, sha256, size, pages, status, checks, info, uploaded_at) "
                               "values (:i, :j, :p, :v, :s, :n, :h, 10, :g, :st, '[]', '{}', now())"), {"i": fid, "j": w.id, "p": pid, "v": version, "s": slot, "n": name, "h": sha, "g": pages, "st": status})
            return fid

        def add_sheet(version, file, number, title, body, rev=None, date=None, page=1):
            pg, sh = str(uuid.uuid4()), str(uuid.uuid4())
            with t.owner.begin() as c:
                c.execute(text("insert into pages (id, jurisdiction_id, project_id, version_id, file_id, number, width, height, rotation, pdf_words, ocr, ocr_words, image_cover, notes, unread, text) "
                               "values (:i, :j, :p, :v, :f, :n, 100, 100, 0, 0, 'none', 0, 0, '[]', '[]', :t)"),
                          {"i": pg, "j": w.id, "p": pid, "v": version, "f": file, "n": page, "t": body})
                c.execute(text("insert into sheets (id, jurisdiction_id, project_id, version_id, page_id, number, title, revision, date, sources, confidence, flags) "
                               "values (:i, :j, :p, :v, :pg, :num, :ti, :r, :d, '{}', 'high', '[]')"), {"i": sh, "j": w.id, "p": pid, "v": version, "pg": pg, "num": number, "ti": title, "r": rev, "d": date})
            return pg

        d1 = add_file(v1, "drawings", "plans.pdf", "a" * 64)
        d2 = add_file(v2, "drawings", "plans.pdf", "b" * 64)
        add_file(v1, "geotech_report", "soils.pdf", "c" * 64)
        add_file(v2, "geotech_report", "soils.pdf", "c" * 64)
        add_file(v1, "other", "old-calcs.pdf", "d" * 64)
        add_file(v2, "other", "energy.pdf", "e" * 64)
        add_file(v2, "other", "junk.pdf", "f" * 64, status="blocked")

        print("files")
        r = admin.get(f"/projects/{pid}/versions/compare", params={"from": 1, "to": 2})
        j = r.json()
        by = {f["name"]: f["status"] for f in j["files"]}
        check(r.status_code == 200 and by == {"plans.pdf": "changed", "soils.pdf": "unchanged", "old-calcs.pdf": "removed", "energy.pdf": "added"}, f"files: changed, unchanged, removed, added; the blocked one is left out ({by})")
        check(j["summary"]["files"] == {"unchanged": 1, "changed": 1, "added": 1, "removed": 1} and j["from"] == 1 and j["to"] == 2, "with a summary")
        check(j["sheets_ready"] is False and j["sheets"] == [], "no sheets read yet: sheets_ready is false and the list is empty")

        print("sheets")
        add_sheet(v1, d1, "S-1", "Foundation plan", "Footing 18 IN wide. Slab 5 in.", rev="A", date="2026-01-05")
        add_sheet(v1, d1, "S-2", "Details", "Detail A  Rebar #4", page=2)
        add_sheet(v1, d1, "S-3", "Notes", "General notes", page=4)
        add_sheet(v1, d1, None, "Unnumbered", "Site sketch", page=3)
        add_sheet(v2, d2, "s-1", "Foundation plan (revised)", "Footing 24 in wide. Slab 5 in. Rebar #5.", rev="B", date="2026-02-03")
        add_sheet(v2, d2, "S-2", "Details", "detail a rebar #4", page=2)
        add_sheet(v2, d2, "S-4", "Roof framing", "Rafters 2x10", page=4)
        add_sheet(v2, d2, None, "Unnumbered", "Site sketch", page=3)
        j = admin.get(f"/projects/{pid}/versions/compare", params={"from": 1, "to": 2}).json()
        sheets = {s["key"]: s for s in j["sheets"]}
        check(j["sheets_ready"] is True and set(sheets) == {"S-1", "S-2", "S-3", "S-4", "plans.pdf, page 3"}, f"sheets are matched by number (case ignored), and an unnumbered one by file and page ({sorted(sheets)})")
        check(sheets["S-1"]["status"] == "changed" and set(sheets["S-1"]["moved"]) == {"title", "revision", "date"} and sheets["S-1"]["words_added"] >= 2 and sheets["S-1"]["words_removed"] >= 1,
              "S-1 changed: its title, revision and date moved, words came and went")
        check(sheets["S-2"]["status"] == "unchanged", "S-2: the same text apart from case and spacing is unchanged")
        check(sheets["S-3"]["status"] == "removed" and sheets["S-4"]["status"] == "added", "S-3 is removed, S-4 added")
        check(sheets["plans.pdf, page 3"]["status"] == "unchanged", "the unnumbered sheet is unchanged")
        check(sheets["S-1"]["page_id_from"] and sheets["S-1"]["page_id_to"] and "page_id_from" not in sheets["S-4"] and "page_id_to" not in sheets["S-3"], "changed sheets point at both pages; added and removed at one")
        check(j["summary"]["sheets"] == {"unchanged": 2, "changed": 1, "added": 1, "removed": 1}, "the sheet summary")
        back = admin.get(f"/projects/{pid}/versions/compare", params={"from": 2, "to": 1}).json()
        check({s["key"]: s["status"] for s in back["sheets"]}["S-3"] == "added" and {s["key"]: s["status"] for s in back["sheets"]}["S-4"] == "removed", "the other way round, added and removed swap")

        print("refused")
        check(admin.get(f"/projects/{pid}/versions/compare", params={"from": 1, "to": 1}).status_code == 422, "the same version twice: 422")
        check(admin.get(f"/projects/{pid}/versions/compare", params={"from": 1, "to": 9}).status_code == 404, "a version that does not exist: 404")
        check(admin.get(f"/projects/{pid}/versions/compare", params={"from": 1}).status_code == 422, "a missing parameter: 422")
        check(alice.get(f"/projects/{pid}/versions/compare", params={"from": 1, "to": 2}).status_code in (403, 404), "the applicant cannot")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
