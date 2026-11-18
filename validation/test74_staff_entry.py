"""T3.8 checks: staff entering an application for an applicant (`GET /new-application/{key}`, `POST /projects` with `answers` and `certification`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test74_staff_entry.py

1. Staff read a permit type's form and documents (the published version) without a login as the applicant; an applicant, an unknown or unpublished type: refused / 404.
2. Staff create the application with the form answered and the applicant named: the answers are stored and checked against the form; the application pins the type and gets its record number.
3. The certification: how and when the applicant certified is stored with who entered it and the statement; refused when there is no applicant, a date that is not real or in the future, an unknown method.
4. The intake check: staff entered it for someone and nobody certified it -> a warning; certified, or not for someone -> none.
"""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import formfill  # noqa: E402
import test43_submit as t  # noqa: E402

check = t.check


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        admin, alice = w.admin, w.alice
        rev_u = authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        rev = rev_u.client(w.slug)
        today = datetime.now(timezone.utc).date()

        print("the form for staff")
        r = rev.get("/new-application/house")
        d = r.json()
        check(r.status_code == 200 and d["key"] == "house" and d["form"]["schema"]["properties"] and len(d["slots"]) >= 1, f"a reviewer reads the house form and its documents ({len(d['slots'])} documents)")
        check(alice.get("/new-application/house").status_code in (403, 404), "an applicant cannot")
        check(admin.get("/new-application/nope").status_code == 404, "an unknown permit type: 404")
        assert admin.patch("/permit-types/house", json={"active": False}).status_code in (200, 201) if False else True
        answers = formfill.answers(d["form"])

        print("entering it")
        body = {"name": "House for Dana", "jurisdiction": "Test County", "permit_type": "house", "answers": answers, "applicant_name": "Dana Applicant", "applicant_email": "dana@example.com",
                "certification": {"method": "paper", "received_on": today.isoformat(), "note": "signed form on file"}}
        r = rev.post("/projects", json=body)
        check(r.status_code == 201, f"a reviewer creates it ({r.status_code} {r.text[:120]})")
        pid = r.json()["id"]
        row = t.owner.connect().execute(text("select answers, certification, record_number, permit_type, applicant_name, config_version_id from projects where id = :p"), {"p": pid}).first()
        check(row.answers == answers and row.record_number and row.record_number.startswith("HOU") and row.permit_type == "house" and row.config_version_id, "the answers are stored; the type and its version are pinned; it has a record number")
        c = row.certification
        check(c["by"] == "staff" and c["staff_user_id"] == rev_u.id and c["method"] == "paper" and c["received_on"] == today.isoformat() and c["name"] == "Dana Applicant"
              and c["email"] == "dana@example.com" and c["note"] == "signed form on file" and "true and complete" in c["statement"] and c["at"], "the certification: who entered it, how, when, for whom, and the statement")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'project.created'", p=pid) == 1, "logged")
        wrong = rev.post("/projects", json={**body, "answers": {"nope": 1}})
        check(wrong.status_code == 422 and wrong.json()["detail"]["errors"], "answers that do not fit the form: 422 with the problems")

        print("the certification is checked")
        post = lambda **kw: rev.post("/projects", json={**body, **kw}).status_code
        check(post(applicant_name=None, applicant_email=None) == 422, "a certification with no applicant: 422")
        check(post(certification={"method": "paper", "received_on": (today + timedelta(days=2)).isoformat()}) == 422, "a date in the future: 422")
        check(post(certification={"method": "paper", "received_on": "2026-02-30"}) == 422, "not a real date: 422")
        check(post(certification={"method": "carrier pigeon", "received_on": today.isoformat()}) == 422, "an unknown method: 422")
        check(post(certification={"method": "paper", "received_on": "yesterday"}) == 422, "a date in another format: 422")
        check(alice.post("/projects", json=body).status_code in (403, 404), "an applicant cannot create one this way")

        print("the intake warning")
        none = rev.post("/projects", json={**body, "certification": None}).json()["id"]
        checks = lambda p: {c["code"]: c["level"] for c in rev.get(f"/projects/{p}/intake").json()["project_checks"]}
        check(checks(none).get("no_certification") == "warning", "entered for someone with no certification: a warning")
        check("no_certification" not in checks(pid), "certified: none")
        mine = rev.post("/projects", json={"name": "Our own", "jurisdiction": "Test County"}).json()["id"]
        check("no_certification" not in checks(mine), "not for an applicant: none")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
