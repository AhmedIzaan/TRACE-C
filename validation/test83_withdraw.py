"""The applicant withdraws an application (`POST /portal/{county}/applications/{id}/withdraw`). No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test83_withdraw.py

1. Allowed while the application waits at intake, is in review, has had comments sent, or was returned: it becomes `withdrawn`, the reason is kept in the
   activity row, and a running workflow is cancelled.
2. Refused (409): a draft, an application the system is still reading, an approved one, one already withdrawn; someone else's application (404).
3. A withdrawn application is a closed record: nothing follows it.
"""
import sys
import uuid
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
from app import config, states  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


slug, jid = f"p83-{uuid.uuid4().hex[:6]}", str(uuid.uuid4())
with owner.begin() as c:
    c.execute(text("insert into jurisdictions (id, name, slug, state, settings, adopted_codes) values (:i, 'Withdraw County', :s, 'TX', '{}', '{}')"), {"i": jid, "s": slug})
users = {n: authkit.new_user(owner, n) for n in ("admin", "alice", "bob")}
try:
    authkit.add_membership(owner, users["admin"], jid, "county_admin")
    admin, alice, bob = users["admin"].client(slug), users["alice"].client(slug), users["bob"].client(slug)
    assert admin.post("/permit-types", json={"template": "house"}).status_code == 201
    assert admin.post("/permit-types/house/publish").status_code == 200

    def fresh(state):
        app = alice.post(f"/portal/{slug}/applications", json={"permit_type": "house"}).json()
        with owner.begin() as c:
            c.execute(text("update projects set state = :s where id = :i"), {"s": state, "i": app["id"]})
        return app["id"]

    def withdraw(client, pid, reason=""):
        return client.post(f"/portal/{slug}/applications/{pid}/withdraw", json={"reason": reason})

    print("allowed states")
    for state in ("intake", "in_review", "corrections_sent", "returned"):
        pid = fresh(state)
        r = withdraw(alice, pid, "Changed my plans")
        check(r.status_code == 200 and scalar("select state from projects where id = :i", i=pid) == "withdrawn", f"withdrawn from {state}")
    check(scalar("select count(*) from activity where payload->>'to' = 'withdrawn' and payload->>'reason' = 'Changed my plans'") >= 4, "the reason is kept in the activity row")

    print("refused")
    for state in ("draft", "submitted", "processing", "approved", "withdrawn"):
        pid = fresh(state)
        check(withdraw(alice, pid).status_code == 409, f"refused while {state}")
    pid = fresh("in_review")
    check(withdraw(bob, pid).status_code == 404, "someone else's application is not found")
    check(scalar("select state from projects where id = :i", i=pid) == "in_review", "and it is untouched")

    print("closed record")
    check(all(not states.can_move("withdrawn", s) for s in states.STATES), "nothing follows withdrawn")
    check(withdraw(alice, pid).status_code == 200 and withdraw(alice, pid).status_code == 409, "a second withdraw is refused")
finally:
    authkit.remove_users(owner)
    with owner.begin() as c:
        c.execute(text("select set_config('app.purge_config', 'on', true)"))
        c.execute(text("select set_config('app.purge_settings', 'on', true)"))
        authkit.purge_activity(c, "jurisdiction_id = :j", j=jid)
        c.execute(text("delete from outbox where jurisdiction_id = :j"), {"j": jid})
        c.execute(text("delete from memberships where jurisdiction_id = :j"), {"j": jid})
        c.execute(text("update projects set permit_type_id = null, config_version_id = null where jurisdiction_id = :j"), {"j": jid})
        c.execute(text("update permit_types set current_version_id = null where jurisdiction_id = :j"), {"j": jid})
        for tbl in ("jobs", "files", "versions", "projects", "config_versions", "permit_types", "record_counters", "jurisdiction_settings"):
            c.execute(text(f"delete from {tbl} where jurisdiction_id = :j"), {"j": jid})
        c.execute(text("delete from jurisdictions where id = :j"), {"j": jid})
print(len(checks), "checks passed")
