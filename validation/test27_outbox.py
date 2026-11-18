"""T1.5 checks: the outbox and the email adapter. No Gemini calls.

    docker compose run --rm --no-deps -v "$PWD/validation:/code/validation" -v "$PWD/cache:/code/cache" api python /code/validation/test27_outbox.py

Runs inside the api container (database as fyp_app; the owner `fyp` is used only for set-up and clean-up).
1. Isolated part (a throwaway schema `t27` with its own copy of the outbox table, so the real workers never see these
   rows; mails go to a temporary folder): the table, privileges and no row security; a rolled-back transaction adds no row
   and sends nothing; one row gives one email file; a worker that dies after claiming, or after sending and before
   marking, leaves a stale `sending` row that is recovered and ends with exactly one file per row; a failing send backs off
   (1, 5, 30 ... min) and fails for good after 8 attempts; claims never overlap; templates render.
2. Stack part (the real table, the running worker and scheduler, mail in cache/mail): a row added through the app and
   committed is sent within seconds (the commit enqueues `send_outbox`); a row inserted without any trigger is found by the
   scheduler and sent within ~35 s; a rolled-back add leaves nothing. Its rows and files are removed afterwards.
   Skip it with `--no-stack`.
"""
import sys
import tempfile
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from sqlalchemy import create_engine, text  # noqa: E402

from app import config, db, mailer, outbox  # noqa: E402
from app.db import Session, use_dev_default  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
REAL_TRIGGER = outbox.trigger
checks = []
SCHEMA = "t27"


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.begin() as c:
        result = c.execute(text(sql), params)
        return result.scalar() if result.returns_rows else None


def row(row_id, table="outbox"):
    with owner.connect() as c:
        return c.execute(text(f"select status, attempts, next_attempt_at, last_error, sent_at, claimed_at, jurisdiction_id from {table} where id = :i"), {"i": row_id}).one()


def new_email(session, name="Ada", note=None):
    return outbox.add(session, "email", {"to": f"{name.lower()}@example.invalid", "template": "test_message",
                                          "context": {"name": name, "note": note}})


def files(directory):
    return sorted(p.name for p in Path(directory).glob("*.eml"))


def now():
    return datetime.now(timezone.utc)


def isolated():
    print("isolated part (schema t27)")
    mail = Path(tempfile.mkdtemp(prefix="mail27_"))
    config.MAIL_DIR = mail
    triggers = []
    outbox.trigger = lambda: triggers.append(1)       # the commit hook calls this; counted instead of enqueueing
    use_dev_default()

    # --- table and privileges (public) ---
    check(scalar("select count(*) from pg_tables where schemaname='public' and tablename='outbox'") == 1, "table outbox exists")
    check(scalar("select relrowsecurity or relforcerowsecurity from pg_class where oid = 'public.outbox'::regclass") is False,
          "outbox is a platform table: no row-level security")
    check(all(scalar(f"select has_table_privilege('fyp_app','outbox','{p}')") for p in ("SELECT", "INSERT", "UPDATE", "DELETE")),
          "fyp_app can select, insert, update and delete outbox rows")
    check(scalar("select count(*) from alembic_version") == 1, "the database has an alembic version (the outbox migration e5a2c8d41f69 is in its history)")

    # --- templates ---
    subject, text_, html = mailer.render("test_message", {"name": "Ada <b>", "note": "n1"})
    check(subject == "Test message for Ada <b>" and "Hello Ada <b>," in text_ and "Note: n1" in text_, "template: subject line and text are rendered")
    check(html is not None and "Ada &lt;b&gt;" in html, "template: the html part is rendered and escaped")
    try:
        mailer.render("test_message", {})
        missing = False
    except Exception:
        missing = True
    check(missing, "template: a missing variable is an error (not an empty string)")

    # --- the isolated table ---
    with owner.begin() as c:
        c.execute(text(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE"))
        c.execute(text(f"CREATE SCHEMA {SCHEMA}"))
        c.execute(text(f"CREATE TABLE {SCHEMA}.outbox (LIKE public.outbox INCLUDING ALL)"))
        c.execute(text(f"GRANT USAGE ON SCHEMA {SCHEMA} TO fyp_app"))
        c.execute(text(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {SCHEMA}.outbox TO fyp_app"))
    engine = create_engine(config.DATABASE_URL, connect_args={"options": f"-c search_path={SCHEMA},public"})
    Session.configure(bind=engine)
    T = f"{SCHEMA}.outbox"
    try:
        # rollback / commit
        with Session() as s:
            new_email(s, "Rolled")
            s.flush()
            s.rollback()
        check(scalar(f"select count(*) from {T}") == 0 and not triggers, "rolled back transaction: no outbox row, no send triggered")
        with Session() as s:
            new_email(s, "Rolled")
            s.rollback()
            s.commit()
        check(scalar(f"select count(*) from {T}") == 0 and not triggers, "rollback then an empty commit: still nothing triggered")
        check(outbox.run_once() == 0 and files(mail) == [], "worker pass over an empty outbox sends nothing")
        with Session() as s:
            s.execute(text("select 1"))
            s.commit()
        check(not triggers, "a commit that added no outbox row triggers nothing")

        # one row, one email
        with Session() as s:
            r = new_email(s, "Ada", "hello")
            s.commit()
            rid = r.id
        check(triggers == [1], "commit with an outbox row triggers send_outbox once")
        st = row(rid, T)
        check(st.status == "pending" and st.attempts == 0 and st.jurisdiction_id is not None, "row is pending, no attempts, jurisdiction recorded for reporting")
        check(outbox.run_once() == 1, "worker pass sends one row")
        check(files(mail) == [f"{rid}.eml"], "exactly one mail file, named by the outbox id")
        mail_text = (mail / f"{rid}.eml").read_text()
        check("To: ada@example.invalid" in mail_text and "Subject: Test message for Ada" in mail_text and f"X-Idempotency-Key: {rid}" in mail_text
              and "Note: hello" in mail_text, "the file holds recipient, subject, idempotency key and the rendered text")
        st = row(rid, T)
        check(st.status == "sent" and st.sent_at is not None and st.attempts == 1, "row is marked sent with the time and one attempt")
        check(outbox.run_once() == 0 and files(mail) == [f"{rid}.eml"], "a second pass sends nothing more (still one file)")

        # claims never overlap
        with Session() as s:
            ids = [new_email(s, f"Pair{i}").id for i in range(2)]
            s.commit()
        with Session() as a, Session() as b:
            got_a, got_b, got_c = outbox.claim(a, 1), outbox.claim(b, 1), outbox.claim(a, 1)
        check(len(got_a) == 1 and len(got_b) == 1 and got_a[0].id != got_b[0].id and got_c == [] and {got_a[0].id, got_b[0].id} == set(ids),
              "two claims get different rows and a third gets none")
        # They are now 'sending' (a worker took them) and never marked: the crash cases below.
        # Crash 1: died after the claim, before sending.
        crash1, crash2 = ids
        before = files(mail)
        check(outbox.run_once() == 0, "rows claimed a moment ago are not taken again (the other worker may still be sending)")
        # Crash 2: a worker sent the mail and died before marking it.
        row2 = next(r for r in (got_a[0], got_b[0]) if r.id == crash2)
        outbox.send_one(row2)
        check(files(mail) == sorted(before + [f"{crash2}.eml"]), "crash 2 set-up: the mail of the second row was written, its row is still 'sending'")
        scalar(f"update {T} set claimed_at = now() - interval '11 minutes' where status = 'sending'")
        check(row(crash1, T).status == "sending" and row(crash2, T).status == "sending", "both rows are stale 'sending' rows (claimed 11 min ago)")
        check(outbox.run_once() == 2, "next pass recovers both stale rows and sends them")
        want = sorted(before + [f"{crash1}.eml", f"{crash2}.eml"])
        check(files(mail) == want, "after recovery: exactly one mail file per row (the resend of the already-sent mail wrote the same file, no duplicate)")
        check(row(crash1, T).status == "sent" and row(crash2, T).status == "sent" and row(crash1, T).attempts == 2, "both rows end 'sent' (second attempt)")

        # backoff
        real = outbox.HANDLERS["email"]
        calls = []

        def failing(payload, key):
            calls.append(key)
            raise RuntimeError("provider unavailable")
        outbox.HANDLERS["email"] = failing
        try:
            with Session() as s:
                bid = new_email(s, "Slow").id
                s.commit()
            delays = [1, 5, 30, 120, 360, 720, 1440]
            for attempt in range(1, 9):
                started = now()
                outbox.run_once()
                st = row(bid, T)
                check(len(calls) == attempt and st.attempts == attempt and "provider unavailable" in (st.last_error or ""), f"attempt {attempt} was made and the error stored")
                if attempt < 8:
                    wait = (st.next_attempt_at - started).total_seconds() / 60
                    check(st.status == "pending" and delays[attempt - 1] - 0.1 < wait < delays[attempt - 1] + 0.1,
                          f"attempt {attempt} failed: pending again, next try in {delays[attempt - 1]} min")
                    n = len(calls)
                    outbox.run_once()
                    if len(calls) != n:
                        raise AssertionError("a row that is not due was sent again")
                    scalar(f"update {T} set next_attempt_at = now() where id = :i", i=bid)
                else:
                    check(st.status == "failed", "attempt 8 failed: the row is 'failed' for good")
            scalar(f"update {T} set next_attempt_at = now() where id = :i", i=bid)
            outbox.run_once()
            check(len(calls) == 8 and row(bid, T).status == "failed", "a failed row is not tried again")
            check(not (mail / f"{bid}.eml").exists(), "nothing was written for the failing row")
            # unknown kind
            with Session() as s:
                uid = outbox.add(s, "carrier_pigeon", {}).id
                s.commit()
            outbox.run_once()
            st = row(uid, T)
            check(st.status == "pending" and st.attempts == 1 and "no handler" in st.last_error, "an unknown kind fails and backs off like any error")
        finally:
            outbox.HANDLERS["email"] = real
        # a row stuck 'sending' with all attempts used goes to failed, not round again
        with Session() as s:
            sid = new_email(s, "Stuck").id
            s.commit()
        scalar(f"update {T} set status='sending', attempts=8, claimed_at = now() - interval '11 minutes' where id = :i", i=sid)
        outbox.run_once()
        check(row(sid, T).status == "failed", "a stale row with no attempts left becomes 'failed'")
    finally:
        Session.configure(bind=db.engine)
        engine.dispose()
        scalar(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
        for p in mail.glob("*"):
            p.unlink()
        mail.rmdir()


def wait_for(predicate, seconds):
    end = time.time() + seconds
    while time.time() < end:
        if predicate():
            return round(seconds - (end - time.time()), 1)
        time.sleep(0.5)
    return None


def stack():
    print("stack part (real table, worker and scheduler)")
    outbox.trigger = REAL_TRIGGER      # the isolated part counted triggers instead; here the real one runs
    use_dev_default()
    mail = Path("/code/cache/mail")
    created = []
    try:
        # rolled back
        with Session() as s:
            r = new_email(s, "StackRolled")
            s.flush()
            created.append(r.id)
            s.rollback()
        check(scalar("select count(*) from outbox where id = :i", i=created[-1]) == 0, "stack: a rolled-back add leaves no row")
        # added through the app, committed: the commit enqueues send_outbox
        with Session() as s:
            r = new_email(s, "StackApp", "via the app")
            s.commit()
            app_id = r.id
        created.append(app_id)
        took = wait_for(lambda: row(app_id).status == "sent", 30)
        check(took is not None, f"stack: a row added through the app is sent by the worker ({took} s)")
        check((mail / f"{app_id}.eml").exists() and "Subject: Test message for StackApp" in (mail / f"{app_id}.eml").read_text(),
              "stack: its mail file is in cache/mail")
        # inserted without any trigger: only the scheduler can find it
        sched_id = str(uuid.uuid4())
        created.append(sched_id)
        with owner.begin() as c:
            c.execute(text("insert into outbox (id, kind, payload) values (:i, 'email', cast(:p as jsonb))"),
                      {"i": sched_id, "p": '{"to": "sched@example.invalid", "template": "test_message", "context": {"name": "Sched", "note": null}}'})
        took = wait_for(lambda: row(sched_id).status == "sent", 45)
        check(took is not None and took <= 40, f"stack: a row nobody triggered is enqueued by the scheduler and sent ({took} s, interval {config.SCHEDULER_INTERVAL} s)")
        check((mail / f"{sched_id}.eml").exists(), "stack: its mail file is in cache/mail")
    finally:
        with owner.begin() as c:
            for i in created:
                c.execute(text("delete from outbox where id = :i"), {"i": i})
        for i in created:
            (mail / f"{i}.eml").unlink(missing_ok=True)
    check(scalar("select count(*) from outbox where id = any(:ids)", ids=created) == 0 and not any((mail / f"{i}.eml").exists() for i in created),
          "stack: test rows and files removed")


if __name__ == "__main__":
    isolated()
    if "--no-stack" not in sys.argv:
        stack()
    print(f"\nALL {len(checks)} CHECKS PASSED")
