"""T4.1 checks: live progress as server-sent events (`app/progress.py`). No Gemini calls: the extraction job the submit queues is
caught, and the worker's body is run empty.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test45_progress.py

One throwaway county, one submitted house application (state processing, extraction queued).
1. The applicant's stream: starts with the current state and a progress number, sends only changes, ends when the worker has moved it
   to intake; a failed job ends it with `failed`; the applicant sees no step names and no error text.
2. The staff stream: every job with its step; ends when nothing is running.
3. Over HTTP: text/event-stream with the first event and an end; another account gets 404 on both; a quiet stream sends keep-alives.
"""
import json
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import text  # noqa: E402

import test43_submit as t  # noqa: E402
from app import progress  # noqa: E402

check = t.check


def events(chunks):
    """(name, data) of each event in a list of stream chunks; comments are ('comment', text)."""
    out = []
    for chunk in chunks:
        for block in chunk.strip().split("\n\n"):
            if block.startswith(":"):
                out.append(("comment", block))
            elif block.startswith("event:"):
                name, data = block.split("\n", 1)
                out.append((name[6:].strip(), json.loads(data[5:])))
    return out


def main():
    t.cleanup([r[0] for r in t.owner.connect().execute(text("select id from jurisdictions where slug like 'p43-%'"))])
    w = t.build()
    try:
        app = t.draft(w)
        t.documents(w, app)
        pid = app["id"]
        assert t.submit(w.alice, w, pid).status_code == 200
        job = t.queued[0]

        print("applicant stream")
        steps = []

        def sleeper(_):
            steps.append(len(steps))
            if len(steps) == 1:       # the worker has started: 40 %
                with t.owner.begin() as c:
                    c.execute(text("update jobs set status = 'running', progress = 0.4, step = 'Reading pages' where id = :j"), {"j": job})
            elif len(steps) == 2:     # nothing changed: a quiet check
                pass
            elif len(steps) == 3:     # the worker finishes
                t.jobs._run(job, w.id, lambda session, j: None)

        got = events(list(progress.stream(w.id, pid, progress.applicant, poll=0, sleep=sleeper)))
        names = [n for n, _ in got]
        check(names == ["progress", "progress", "progress", "end"], f"start, 40 %, finished, end (the quiet check sends nothing): {names}")
        check(got[0][1]["state"] == "processing" and got[0][1]["progress"] == 0.0 and not got[0][1]["done"], "it starts with the current state")
        check(got[1][1]["progress"] == 0.4, "then the new progress")
        check(got[2][1]["state"] == "intake" and got[2][1]["done"], "then intake, done")
        check("step" not in json.dumps(got) and "error" not in json.dumps(got).replace('"failed"', ""), "the applicant's events carry no step names or errors")

        print("failed job")
        with t.owner.begin() as c:
            c.execute(text("update projects set state = 'processing' where id = :p"), {"p": pid})
            c.execute(text("insert into jobs (id, jurisdiction_id, project_id, version_id, kind, status, progress, error, steps, summary, gemini_calls, created_at) "
                           "select :n, jurisdiction_id, project_id, version_id, 'extraction', 'failed', 0.3, 'secret traceback', '[]', '{}', 0, now() + interval '1 second' "
                           "from jobs where id = :j"), {"n": str(uuid.uuid4()), "j": job})
        got = events(list(progress.stream(w.id, pid, progress.applicant, poll=0, sleep=lambda _: None)))
        check(got[0][1]["failed"] and got[0][1]["done"] and got[-1][0] == "end" and "secret" not in json.dumps(got), "a failed job ends the stream with failed, no error text")

        print("staff stream")
        with t.owner.begin() as c:
            c.execute(text("update jobs set status = 'running', step = 'Sheets', progress = 0.5 where project_id = :p and status = 'failed'"), {"p": pid})
        calls = []

        def finish(_):
            calls.append(1)
            with t.owner.begin() as c:
                c.execute(text("update jobs set status = 'done', progress = 1, step = null where project_id = :p and status = 'running'"), {"p": pid})

        got = events(list(progress.stream(w.id, pid, progress.staff, poll=0, sleep=finish)))
        check([n for n, _ in got] == ["progress", "progress", "end"], "staff: start, finished, end")
        check(got[0][1]["busy"] and any(j["step"] == "Sheets" and j["progress"] == 0.5 for j in got[0][1]["jobs"]), "staff see each job with its step and progress")
        check(not got[1][1]["busy"] and got[1][1]["done"], "and when nothing runs, done")

        print("keep-alive")
        with t.owner.begin() as c:
            c.execute(text("update jobs set status = 'running' where project_id = :p and kind = 'extraction'"), {"p": pid})
        n = []
        out = []
        gen = progress.stream(w.id, pid, progress.staff, poll=0, sleep=lambda _: None)
        for chunk in gen:
            out.append(chunk)
            n.append(1)
            if len(n) > 20:
                break
        gen.close()
        check(any(c.startswith(": keep-alive") for c in out), "a quiet stream sends a keep-alive comment")
        with t.owner.begin() as c:
            c.execute(text("update jobs set status = 'done' where project_id = :p"), {"p": pid})

        print("over HTTP")
        with w.alice.stream("GET", f"/portal/{w.slug}/applications/{pid}/progress") as r:
            body = "".join(r.iter_text())
            check(r.status_code == 200 and r.headers["content-type"].startswith("text/event-stream") and r.headers["cache-control"].startswith("no-cache"),
                  "the applicant's stream: 200, text/event-stream, no-cache")
        check("event: progress" in body and "event: end" in body, "with a first event and an end")
        check(w.bob.get(f"/portal/{w.slug}/applications/{pid}/progress").status_code == 404, "another account: 404 on the applicant's stream")
        with w.admin.stream("GET", f"/projects/{pid}/progress", headers={"X-Jurisdiction": w.slug}) as r:
            body = "".join(r.iter_text())
            check(r.status_code == 200 and "event: end" in body, "county staff's stream: 200 and an end")
        check(w.bob.get(f"/projects/{pid}/progress").status_code in (403, 404), "another account: refused on the staff stream")
    finally:
        t.cleanup([w.id])
    check(t.scalar("select count(*) from jurisdictions where slug like 'p43-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(t.checks)} checks)")


if __name__ == "__main__":
    main()
