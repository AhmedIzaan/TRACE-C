"""Helpers for tests that call the API in the container through FastAPI's TestClient: a logged-in client, and throwaway users
with memberships (created and removed as the database owner, so they bypass row-level security). Imported by test24, test26, test29.

    admin_client()                     # the seeded dev admin (DEV_ADMIN_EMAIL / DEV_ADMIN_PASSWORD from dev.env), county demo
    user = new_user(owner)             # a verified user with a password; `user.client(slug)` is a logged-in TestClient
    add_membership(owner, user, jurisdiction_id, "reviewer")
    user = new_user(owner, "root", root=True)               # a platform root (T1.4): the flag is set as the owner; `user.client()` also marks
                                                            # the session as having passed the second factor (T1.8); `verified=False` does not
    secret = enrol_mfa(owner, user)                         # turn a root's two-factor sign-in on with a random secret (as the owner)
    purge_activity(conn, "jurisdiction_id = :j", j=...)   # delete activity rows (append-only table) in a clean-up
    purge_platform_events(conn, "...")                    # the same for the platform audit log (also done by remove_users)
    remove_users(owner)                # deletes the users made here (their memberships and sessions go with them)
"""
import os
import uuid

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text

from app import auth, config, mfa
from app.main import app

# The write limit (T10.6) counts every unsafe request from one session, or from one address when there is no session: all the test clients share the address "testclient", so a run of heavy tests one
# after another would be refused with 429 for reasons that have nothing to do with what they test. It is off here; test65 turns it on for itself.
config.WRITES_PER_MINUTE = 0

ORIGIN = "http://localhost:3001"             # in CORS_ORIGINS: the API wants an Origin when a request carries the session cookie
PASSWORD = "a long throwaway passphrase 42"
DOMAIN = "authkit.invalid"


def client_as(email, password, slug="demo", verified=True):
    """A TestClient logged in as this account; every request names the county `slug` (change it with `c.headers[...]`). For a platform
    root, `verified` (the default) also marks the session as having passed the second factor, as the owner, so tests that are not about
    it can use /platform and support grants; `verified=False` leaves the root at `mfa_required` / `mfa_setup_required` (T1.8)."""
    client = TestClient(app, headers={"Origin": ORIGIN, "X-Jurisdiction": slug})
    reply = client.post("/auth/login", json={"email": email, "password": password})
    assert reply.status_code == 200, f"login of {email} failed: {reply.status_code} {reply.text}"
    if verified and reply.json().get("mfa") in ("required", "setup_required"):
        mark_verified(client)
    return client


def mark_verified(client):
    """Set `sessions.mfa_at` of this client's session, as the owner."""
    engine = create_engine(config.MIGRATION_DATABASE_URL)
    with engine.begin() as c:
        n = c.execute(text("update sessions set mfa_at = now() where id = :i"), {"i": auth.digest(client.cookies.get(auth.COOKIE))}).rowcount
    engine.dispose()
    assert n == 1, "no session to mark"


def enrol_mfa(owner, user, secret=None):
    """Turn the second factor on for this user (as the owner) with `secret` (random by default); returns the secret."""
    secret = secret or mfa.new_secret()
    with owner.begin() as c:
        c.execute(text("delete from user_mfa where user_id = :u"), {"u": user.id})
        c.execute(text("insert into user_mfa (user_id, secret_enc, enabled_at, last_step) values (:u, :s, now(), 0)"), {"u": user.id, "s": mfa.encrypt(secret)})
    return secret


def admin_client(slug="demo"):
    return client_as(os.environ["DEV_ADMIN_EMAIL"], os.environ["DEV_ADMIN_PASSWORD"], slug)


class NewUser:
    def __init__(self, id, email):
        self.id, self.email = id, email

    def client(self, slug="demo", verified=True):
        return client_as(self.email, PASSWORD, slug, verified)


def new_user(owner, tag="u", name="Test User", root=False):
    user_id, email = str(uuid.uuid4()), f"{tag}-{uuid.uuid4().hex[:8]}@{DOMAIN}"
    with owner.begin() as c:
        c.execute(text("insert into users (id, email, name, password_hash, email_verified_at, is_platform_root) values (:i, :e, :n, :h, now(), :r)"),
                  {"i": user_id, "e": email, "n": name, "h": auth.hash_password(PASSWORD), "r": root})
    return NewUser(user_id, email)


def add_membership(owner, user, jurisdiction_id, role, limits=None):
    import json
    with owner.begin() as c:
        c.execute(text("insert into memberships (id, jurisdiction_id, user_id, role, limits) values (:i, :j, :u, :r, cast(:l as jsonb))"),
                  {"i": str(uuid.uuid4()), "j": jurisdiction_id, "u": user.id, "r": role, "l": json.dumps(limits or {})})


def purge_activity(conn, where="true", **params):
    """Delete activity rows as the owner, for clean-up (the log is append-only: only a transaction that sets
    `app.purge_activity` may delete, and only the owner has the privilege). `conn` is an open `owner.begin()` connection."""
    conn.execute(text("select set_config('app.purge_activity', 'on', true)"))
    conn.execute(text(f"delete from activity where {where}"), params)


def purge_platform_events(conn, where="true", **params):
    """Delete platform audit rows as the owner, for clean-up (append-only: only a transaction that sets `app.purge_platform_events`).
    `conn` is an open `owner.begin()` connection."""
    conn.execute(text("select set_config('app.purge_platform_events', 'on', true)"))
    conn.execute(text(f"delete from platform_events where {where}"), params)


def purge_events_of_users(conn, pattern):
    """Delete the platform audit rows of the users whose email matches the LIKE `pattern` (their own acts, and failed logins
    that name them by the sha256 of the email, and everything an in-process TestClient did); call before the users are deleted."""
    purge_platform_events(conn, "actor_user_id in (select id from users where email like :p) or payload->>'email_hash' in "
                                "(select encode(sha256(convert_to(email, 'UTF8')), 'hex') from users where email like :p) "
                                "or ip = 'testclient'", p=pattern)         # 'testclient': the peer address of FastAPI's TestClient, never real traffic


def remove_users(owner):
    """Delete every user made by `new_user` (memberships and sessions follow by cascade). Projects they own are set to no owner.
    Their platform audit rows go first."""
    with owner.begin() as c:
        purge_events_of_users(c, f"%@{DOMAIN}")
        c.execute(text(f"delete from users where email like '%@{DOMAIN}'"))
