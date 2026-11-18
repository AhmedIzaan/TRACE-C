"""T3.8 checks: an application staff create for an applicant who has no account yet (A9), claimed by email. No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test44_onbehalf.py

1. Staff create one with the applicant's name and email (a bad email is refused); the activity says who it is for.
2. Before the applicant has an account it is nobody's: not in anyone's list, 404 for others.
3. A verified account under that email gets it on the next look, once; it is logged as claimed, and the history shows it.
4. An unverified account under the email does not get it; someone with another email does not get it.
5. An application with no applicant email is never claimed.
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
from app import config  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
checks = []


def check(condition, what):
    assert condition, what
    checks.append(what)
    print("  ok:", what)


def scalar(sql, **params):
    with owner.connect() as c:
        return c.execute(text(sql), params).scalar()


from test43_submit import cleanup  # noqa: E402  (the same teardown: users, memberships, activity, config)


def main():
    cleanup([r[0] for r in owner.connect().execute(text("select id from jurisdictions where slug like 'p44-%'"))])
    slug, jid = f"p44-{uuid.uuid4().hex[:6]}", str(uuid.uuid4())
    with owner.begin() as c:
        c.execute(text("insert into jurisdictions (id, name, slug, state, settings, adopted_codes) values (:i, 'Behalf County', :s, 'TX', '{}', '{}')"), {"i": jid, "s": slug})
    admin_u, alice_u, bob_u, carl_u = (authkit.new_user(owner, n) for n in ("admin", "alice", "bob", "carl"))
    authkit.add_membership(owner, admin_u, jid, "county_admin")
    with owner.begin() as c:
        c.execute(text("update users set email_verified_at = null where id = :u"), {"u": carl_u.id})
    admin, alice, bob, carl = admin_u.client(slug), alice_u.client(slug), bob_u.client(slug), carl_u.client(slug)
    base = {"name": "Walk-in house", "jurisdiction": "Behalf County"}
    try:
        print("create")
        check(admin.post("/projects", json={**base, "applicant_email": "not an email"}).status_code == 422, "a bad applicant email: 422")
        mixed = alice_u.email.upper()
        r = admin.post("/projects", json={**base, "applicant_name": "  Alice Walker ", "applicant_email": f" {mixed} "})
        check(r.status_code == 201 and r.json()["applicant_email"] == alice_u.email and r.json()["applicant_name"] == "Alice Walker",
              "created for the applicant: name trimmed, email lower-cased")
        pid = r.json()["id"]
        r2 = admin.post("/projects", json={**base, "applicant_email": carl_u.email})
        r3 = admin.post("/projects", json=base)
        check(r2.status_code == 201 and r3.status_code == 201, "two more: one for an unverified account, one with no applicant")
        check(scalar("select count(*) from activity where project_id = :p and event = 'project.created' and payload->>'for' = :e", p=pid, e=alice_u.email) == 1,
              "the activity names who it is for")
        check(scalar("select owner_user_id from projects where id = :p", p=pid) is None, "it is nobody's yet")

        print("before the claim")
        check(bob.get(f"/portal/{slug}/applications/{pid}").status_code == 404, "another account: 404")
        check(pid not in [a["id"] for a in bob.get("/portal/applications").json()], "not in another account's list")
        check(scalar("select owner_user_id from projects where id = :p", p=pid) is None, "still nobody's")

        print("claim")
        mine = alice.get("/portal/applications").json()
        check([a["id"] for a in mine] == [pid], "the verified account sees only its own, and it is there")
        check(scalar("select owner_user_id from projects where id = :p", p=pid) == alice_u.id, "it is now alice's")
        check(scalar("select count(*) from activity where project_id = :p and event = 'application.claimed'", p=pid) == 1, "logged as claimed")
        check(alice.get("/portal/applications").status_code == 200 and scalar("select count(*) from activity where project_id = :p and event = 'application.claimed'", p=pid) == 1,
              "looking again does not claim twice")
        check(alice.get(f"/portal/{slug}/applications/{pid}").status_code == 200, "she opens it")
        events = [e["event"] for e in alice.get(f"/portal/{slug}/applications/{pid}/activity").json()]
        check("application.claimed" in events, "her history shows it")
        check(bob.get(f"/portal/{slug}/applications/{pid}").status_code == 404, "another account still gets 404")

        print("who cannot claim")
        check(carl.get("/portal/applications").json() == [], "an unverified account under the email gets nothing")
        check(scalar("select owner_user_id from projects where id = :p", p=r2.json()["id"]) is None, "so it stays nobody's")
        check(scalar("select owner_user_id from projects where id = :p", p=r3.json()["id"]) is None, "an application with no applicant email is never claimed")
    finally:
        cleanup([jid])
    check(scalar("select count(*) from jurisdictions where slug like 'p44-%'") == 0, "cleanup: the test county is gone")
    print(f"\nALL OK ({len(checks)} checks)")


if __name__ == "__main__":
    main()
