"""T4.2 checks: staff accept a submission into review or return it with a message (`POST /projects/{id}/intake/accept|return`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test46_intake.py

One throwaway county, two submitted house applications moved to intake by the worker (extraction caught, body empty).
1. Only intake can be decided: a submitted (processing) application gets 409; the applicant, an outside account and a platform-less
   stranger are refused (403/404); a return without a message is 422.
2. Accept: state in_review, logged with the staff member, a second decision 409.
3. Return: state returned, the message kept in the log; the applicant reads it on the application (and in nobody else's);
   a returned application cannot be accepted (409).
4. The applicant's history shows the move but not who decided.
"""
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import test43_submit as t  # noqa: E402

check = t.check


def submitted_at_intake(w, to_intake=True):
    app = t.draft(w)
    t.documents(w, app)
    n = len(t.queued)
    assert t.submit(w.alice, w, app["id"]).status_code == 200
    if to_intake:
        t.jobs._run(t.queued[n], w.id, lambda session, job: None)
    return app["id"]


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        first = submitted_at_intake(w)
        second = submitted_at_intake(w)
        waiting = submitted_at_intake(w, to_intake=False)
        check(t.scalar("select state from projects where id = :p", p=first) == "intake" and t.scalar("select state from projects where id = :p", p=waiting) == "processing",
              "set up: two at intake, one still processing")

        print("refused")
        check(w.admin.post(f"/projects/{waiting}/intake/accept").status_code == 409, "a processing application cannot be accepted: 409")
        check(w.admin.post(f"/projects/{waiting}/intake/return", json={"message": "x"}).status_code == 409, "nor returned: 409")
        check(w.alice.post(f"/projects/{first}/intake/accept").status_code in (403, 404), "the applicant cannot accept her own")
        check(w.bob.post(f"/projects/{first}/intake/accept").status_code in (403, 404), "an outside account cannot")
        check(w.admin.post(f"/projects/{first}/intake/return", json={"message": "   "}).status_code == 422, "a return without a message: 422")
        check(w.admin.post(f"/projects/{first}/intake/return", json={}).status_code == 422, "a return with no message field: 422")
        check(t.scalar("select state from projects where id = :p", p=first) == "intake", "nothing changed")

        print("accept")
        r = w.admin.post(f"/projects/{first}/intake/accept")
        check(r.status_code == 200 and r.json()["state"] == "in_review", "accepted: in_review")
        check(t.scalar("select count(*) from activity where project_id = :p and event = 'application.state_changed' and payload->>'to' = 'in_review' "
                       "and payload->>'decision' = 'accepted' and actor_user_id = :u", p=first, u=w.u["admin"].id) == 1, "logged with the staff member")
        check(w.admin.post(f"/projects/{first}/intake/accept").status_code == 409, "a second decision: 409")
        check(w.alice.get(f"/portal/{w.slug}/applications/{first}").json()["state"] == "in_review", "the applicant sees it in review")

        print("return")
        note = "The soils report is missing its last page (p. 14 of 14). Please upload the full report."
        r = w.admin.post(f"/projects/{second}/intake/return", json={"message": f"  {note} "})
        check(r.status_code == 200 and r.json()["state"] == "returned", "returned")
        mine = w.alice.get(f"/portal/{w.slug}/applications/{second}").json()
        check(mine["state"] == "returned" and mine["return_message"] == note and mine["turn"] == "applicant", "the applicant reads the message and it is her turn")
        check(w.alice.get(f"/portal/{w.slug}/applications/{first}").json()["return_message"] is None, "an accepted one has no return message")
        check(w.admin.post(f"/projects/{second}/intake/accept").status_code == 409, "a returned application cannot be accepted: 409")
        history = w.alice.get(f"/portal/{w.slug}/applications/{second}/activity").json()
        moved = [e for e in history if e["event"] == "application.state_changed" and e["detail"].get("to") == "returned"]
        check(len(moved) == 1 and moved[0]["detail"]["message"] == note and moved[0]["by"] == "county" and "actor" not in str(moved[0]),
              "her history shows the return and the message, as the county's")
        check(w.bob.get(f"/portal/{w.slug}/applications/{second}").status_code == 404, "another account cannot read it")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
