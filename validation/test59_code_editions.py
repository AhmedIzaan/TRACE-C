"""T8.1 checks: the code edition of an application (`app/code_editions.py`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test59_code_editions.py

A county that adopted IBC 2021 (from 2022) and IBC 2018 (until 2021), and IRC 2021.
1. An application made by staff gets the editions in force today; one submitted by an applicant gets them on the submission date; they stay as they were when the county's settings change later.
2. A reviewer sets another edition with a reason (a few words; a known edition of a known code); the application says where each edition came from; the same edition twice is 409; the
   county's edition can be put back; there is nothing to put back without an override.
3. Agents read it: the context's editions and `ctx.code(...)` without an edition use the override; an application with none stored falls back to the day it was created.
4. Not for the applicant or an outsider; a closed (approved) application refuses changes.
"""
import sys
from datetime import date
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app.context import Context  # noqa: E402
from app.db import Session, use_jurisdiction  # noqa: E402

check = t.check


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        admin, alice, bob = w.admin, w.alice, w.bob
        rev_u = authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        rev = rev_u.client(w.slug)
        content = {"codes": [{"code": "IBC", "edition": "2018", "effective_from": "2018-01-01", "effective_to": "2021-12-31"},
                             {"code": "IBC", "edition": "2021", "effective_from": "2022-01-01"},
                             {"code": "IRC", "edition": "2021", "effective_from": "2022-01-01"}]}
        assert admin.put("/settings", json={"content": content, "base_version": 0}).status_code == 200

        print("fixed at submit")
        pid = admin.post("/projects", json={"name": "Staff house", "jurisdiction": "x"}).json()["id"]
        got = admin.get(f"/projects/{pid}/code-editions").json()
        check(got["stored"] and {c: v["edition"] for c, v in got["editions"].items()} == {"IBC": "2021", "IRC": "2021"} and all(v["source"] == "county" for v in got["editions"].values()),
              "made by staff: IBC 2021 and IRC 2021, from the county")
        app = t.draft(w)
        t.documents(w, app)
        aid = app["id"]
        check(t.scalar("select code_editions from projects where id = :p", p=aid) is None, "a draft has none yet")
        assert t.submit(alice, w, aid).status_code == 200
        stored = t.scalar("select code_editions from projects where id = :p", p=aid)
        check(stored["IBC"]["edition"] == "2021" and stored["IBC"]["on"] == date.today().isoformat(), "submitted: the editions on the submission date are stored")
        assert admin.put("/settings", json={"content": {"codes": [{"code": "IBC", "edition": "2018", "effective_from": "2018-01-01"}]}, "base_version": 1}).status_code == 200
        check(t.scalar("select code_editions from projects where id = :p", p=aid)["IBC"]["edition"] == "2021", "the county changing its settings later does not move them")
        assert t.scalar("select state from projects where id = :p", p=aid) == "processing"
        t.jobs._run(t.queued[-1], w.id, lambda session, job: None)
        assert admin.post(f"/projects/{aid}/intake/accept").status_code == 200

        print("overrides")
        put = lambda code, **b: rev.put(f"/projects/{aid}/code-editions/{code}", json=b)
        check(put("IBC", edition="2018", reason="x").status_code == 422, "a reason of one letter: 422")
        check(put("IBC", edition="1999", reason="designed to the old code").status_code == 422, "an edition we do not hold: 422")
        check(put("XYZ", edition="2018", reason="designed to the old code").status_code == 422, "a code we do not know: 422")
        r = put("IBC", edition="2018", reason="Permit applied for before the 2021 adoption date")
        o = r.json()["editions"]["IBC"]
        check(r.status_code == 200 and o["edition"] == "2018" and o["source"] == "override" and o["reason"].startswith("Permit applied") and o["by"] == rev_u.id, "set: the edition, where it came from, why and who")
        check(rev.get(f"/projects/{aid}/code-editions").json()["editions"]["IRC"]["source"] == "county", "the other code is still the county's")
        check(put("IBC", edition="2018", reason="the same again, please").status_code == 409, "the same override again: 409")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'application.code_edition_set'", p=aid) == 1, "the change is logged")

        print("agents")
        v = t.scalar("select id from versions where project_id = :p", p=aid)
        with use_jurisdiction(w.id), Session() as s:
            ctx = Context(s, v)
            check(ctx.application["code_editions"]["IBC"]["edition"] == "2018" and ctx._adopted["IBC"] == "2018", "the context says IBC 2018 for this application")
            check(ctx.code("IBC", section="9999.9") is None and ctx.code_search("IBC", prefix="1613") == ctx.code_search("IBC", "2018", "1613"), "and ctx.code_search without an edition uses it")
        with t.owner.begin() as c:
            c.execute(text("update projects set code_editions = null where id = :p"), {"p": pid})
        check(admin.get(f"/projects/{pid}/code-editions").json()["stored"] is False, "an application with none stored says so and falls back to the editions on its creation day")

        print("putting it back")
        r = rev.delete(f"/projects/{aid}/code-editions/IBC")
        check(r.status_code == 200 and r.json()["editions"]["IBC"]["edition"] == "2021" and r.json()["editions"]["IBC"]["source"] == "county", "the county's edition is back (the one for the submission date)")
        check(rev.delete(f"/projects/{aid}/code-editions/IBC").status_code == 409, "nothing to put back now: 409")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'application.code_edition_reset'", p=aid) == 1, "logged")

        print("who and when")
        check(alice.put(f"/projects/{aid}/code-editions/IBC", json={"edition": "2018", "reason": "I would like the old code"}).status_code in (403, 404), "the applicant cannot")
        check(bob.get(f"/projects/{aid}/code-editions").status_code in (403, 404), "nor an outsider read it")
        with t.owner.begin() as c:
            c.execute(text("update projects set state = 'approved' where id = :p"), {"p": aid})
        check(put("IBC", edition="2018", reason="after the approval").status_code == 409, "an approved application refuses changes: 409")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
