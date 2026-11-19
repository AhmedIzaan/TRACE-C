"""T7.1 checks: the county's letterhead on the corrections report (`app/corrections_report.py: letterhead`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test77_report_letterhead.py

1. With branding set (display name, address, phone, email, colour, a logo): page 1 has the logo and the name and contact details, the rule is in the county's colour, and every footer names the county
   as it presents itself.
2. With no branding the report is as before: the county's name, no image.
3. A logo that is missing from storage is skipped: the report still builds, with the text letterhead.
4. The report keeps the letterhead of the day it was built (it is a record): changing the branding later does not change a built report.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

import pymupdf  # noqa: E402
from sqlalchemy import text  # noqa: E402

import test43_submit as t  # noqa: E402
from app import corrections_report, county_settings, storage  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402
from app.models import Project, Round  # noqa: E402

check = t.check


def png(width=64, height=32):
    pix = pymupdf.Pixmap(pymupdf.csRGB, pymupdf.IRect(0, 0, width, height), False)
    pix.clear_with(60)
    return pix.tobytes("png")


def build(w, pid):
    with use_jurisdiction(w.id), Session() as s:
        project = s.get(Project, pid)
        row = s.query(Round).filter_by(project_id=pid).one()
        return corrections_report.build(s, project, row)


def make_round(w, pid):
    version = t.scalar("select id from versions where project_id = :p", p=pid)
    with t.owner.begin() as c:
        c.execute(text("insert into rounds (id, jurisdiction_id, project_id, version_id, number, released_by, released_at, comment_count) "
                       "values (gen_random_uuid()::text, :j, :p, :v, 1, :u, now(), 0)"), {"j": w.id, "p": pid, "v": version, "u": w.u["admin"].id})


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    a, b = t.build(), t.build()
    try:
        pa = a.admin.post("/projects", json={"name": "Letter house", "jurisdiction": "x", "permit_type": "house"}).json()["id"]
        pb = b.admin.post("/projects", json={"name": "Plain house", "jurisdiction": "x", "permit_type": "house"}).json()["id"]
        make_round(a, pa)
        make_round(b, pb)

        print("with branding and a logo")
        branding = {"display_name": "Letterhead County Building Division", "primary_color": "#0f62fe", "contact_email": "permits@letterhead.example", "contact_phone": "(555) 010-0199", "address": "100 Main Street, Springdale"}
        assert a.admin.put("/settings", json={"content": {"branding": branding}}).status_code == 200
        assert a.admin.post("/settings/logo", files={"file": ("mark.png", png(), "image/png")}).status_code == 200
        doc = pymupdf.open(stream=build(a, pa), filetype="pdf")
        first = doc[0]
        text1 = first.get_text()
        check("Letterhead County Building Division" in text1 and "100 Main Street, Springdale" in text1 and "(555) 010-0199" in text1 and "permits@letterhead.example" in text1, "page 1: the display name and the contact details")
        check(len(first.get_images()) == 1, "and the logo")
        pos = {i[7]: first.get_image_bbox(i) for i in first.get_images(full=True)}
        box = list(pos.values())[0]
        check(abs((box.width / box.height) - 2.0) < 0.1 and box.height <= corrections_report.LOGO_HEIGHT + 1, f"scaled to the letterhead's height, not stretched ({box.width:.0f} x {box.height:.0f})")
        check(text1.index("Letterhead County Building Division") < text1.index("Corrections report"), "the letterhead comes first")
        blue = [d for d in first.get_drawings() if d.get("color") and all(abs(x - y) < 0.02 for x, y in zip(d["color"], (15 / 255, 98 / 255, 254 / 255)))
                or d.get("fill") and all(abs(x - y) < 0.02 for x, y in zip(d["fill"], (15 / 255, 98 / 255, 254 / 255)))]
        check(len(blue) >= 1, "the rule under it is in the county's colour")
        check(all("Letterhead County Building Division" in p.get_text() for p in doc) and "Record" in doc[-1].get_text(), "every footer names the county as it presents itself")
        built = build(a, pa)

        print("no branding")
        d2 = pymupdf.open(stream=build(b, pb), filetype="pdf")
        check(b.id and "Submit County" in d2[0].get_text() and len(d2[0].get_images()) == 0 and "Corrections report" in d2[0].get_text(), "the county's name alone, no image, as before")

        print("a logo that cannot be found")
        sha = a.admin.get("/settings").json()["content"]["branding"]["logo"]["sha256"]
        storage.delete(county_settings.logo_key(a.id, sha))
        d3 = pymupdf.open(stream=build(a, pa), filetype="pdf")
        check("Letterhead County Building Division" in d3[0].get_text() and len(d3[0].get_images()) == 0, "the report still builds, with the text letterhead")

        print("a built report is a record")
        assert a.admin.put("/settings", json={"content": {"branding": {**branding, "display_name": "A New Name"}}}).status_code == 200
        check("Letterhead County Building Division" in pymupdf.open(stream=built, filetype="pdf")[0].get_text(), "the report built earlier keeps its letterhead")
        check("A New Name" in pymupdf.open(stream=build(a, pa), filetype="pdf")[0].get_text(), "a report built now has the new one")
    finally:
        t.cleanup([a.id, b.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test counties are gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
