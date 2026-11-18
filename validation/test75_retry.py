"""T4.1 checks: carrying on after a failed run (`POST /projects/{id}/retry`, `jobs.unfinished_steps`, `processing_failed` in the list). No Gemini calls: the vision reader is off, and the failure is made by a step that raises.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test75_retry.py

1. Which steps a failed run left unfinished: those it was asked for with no result, in order; a run asked for a few steps leaves only those.
2. A submitted application whose run fails in the third step stays at processing; the list says it failed; the steps that finished kept their results.
3. Retry (staff): a new run with exactly the unfinished steps; refused while a run is queued, when nothing failed, or for an applicant; logged; the run moves the application on to intake.
"""
import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import authkit  # noqa: E402
import test43_submit as t  # noqa: E402
from app import jobs  # noqa: E402

check = t.check


class J:
    def __init__(self, steps, summary):
        self.steps, self.summary = steps, summary


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    saved_steps, saved_vision = list(jobs.STEPS), os.environ.pop("GEMINI_VISION", None)
    try:
        print("which steps are left")
        keys = jobs.STEP_KEYS
        check(jobs.unfinished_steps(J([], {})) == keys, "asked for nothing (all), nothing done: every step")
        check(jobs.unfinished_steps(J([], {"pages": {}, "documents": {}})) == keys[2:], "two done: the rest, in order")
        check(jobs.unfinished_steps(J(["sheets", "facts"], {"sheets": {}})) == ["facts"], "asked for two, one done: the other")
        check(jobs.unfinished_steps(J(["facts", "pages"], {})) == ["pages", "facts"], "always in the pipeline's order")
        check(jobs.unfinished_steps(J([], {k: {} for k in keys})) == [], "all done: nothing left")

        print("a run that fails")
        rev_u = authkit.new_user(t.owner, "rev")
        authkit.add_membership(t.owner, rev_u, w.id, "reviewer")
        rev = rev_u.client(w.slug)
        app = t.draft(w)
        t.documents(w, app)
        pid = app["id"]
        assert t.submit(w.alice, w, pid).status_code == 200
        first = t.queued[-1]

        def boom(session, job, project, share):
            raise RuntimeError("the reader fell over")
        jobs.STEPS[2] = (jobs.STEPS[2][0], jobs.STEPS[2][1], boom)
        try:
            jobs.run_extraction(first, w.id)
        except Exception:
            pass
        jobs.STEPS[:] = saved_steps
        j = t.owner.connect().execute(text("select status, error, summary from jobs where id = :i"), {"i": first}).first()
        check(j.status == "failed" and "fell over" in j.error and set(j.summary) == {"pages", "documents"}, f"the run failed in the third step; the first two kept their results ({sorted(j.summary)})")
        check(t.scalar("select state from projects where id = :p", p=pid) == "processing", "the application stays at processing")
        check(t.scalar("select count(*) from pages where project_id = :p", p=pid) >= 1, "and the pages it read are there")
        row = next(p for p in rev.get("/projects").json() if p["id"] == pid)
        check(row["processing_failed"] is True, "the staff list says it failed")
        check(all(p["processing_failed"] is False for p in rev.get("/projects").json() if p["id"] != pid), "and only that one")

        print("retry")
        check(w.alice.post(f"/projects/{pid}/retry").status_code in (403, 404), "an applicant cannot retry")
        r = rev.post(f"/projects/{pid}/retry")
        check(r.status_code == 202 and r.json()["steps"] == keys[2:], f"staff retry: a new run with exactly the unfinished steps ({r.json().get('steps')})")
        ev = t.owner.connect().execute(text("select payload from activity where project_id = :p and event = 'extraction.retried'"), {"p": pid}).all()
        check(len(ev) == 1 and ev[0].payload["after"] == first and "fell over" in ev[0].payload["error"], "logged with the run it follows and why that one failed")
        check(rev.post(f"/projects/{pid}/retry").status_code == 409, "a second retry while the first is queued: 409")
        row = next(p for p in rev.get("/projects").json() if p["id"] == pid)
        check(row["processing_failed"] is False, "the list no longer calls it failed (a newer run is on its way)")
        retry_job = r.json()["id"]
        jobs.run_extraction(retry_job, w.id)
        j2 = t.owner.connect().execute(text("select status, summary from jobs where id = :i"), {"i": retry_job}).first()
        check(j2.status == "done" and set(j2.summary) == set(keys[2:]), "the retry ran only the unfinished steps and finished")
        check(t.scalar("select state from projects where id = :p", p=pid) == "intake", "and the application moved on to intake")
        check(rev.post(f"/projects/{pid}/retry").status_code == 409, "nothing failed now: 409")
        check(next(p for p in rev.get("/projects").json() if p["id"] == pid)["processing_failed"] is False, "the list is clear")
        check(rev.post("/projects/nope/retry").status_code == 404, "an unknown application: 404")
    finally:
        jobs.STEPS[:] = saved_steps
        if saved_vision is not None:
            os.environ["GEMINI_VISION"] = saved_vision
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
