"""T16.5 checks: a person changes their own name (`PUT /auth/me`); the password change that the account page uses. No Gemini calls.

    docker compose run --rm --no-deps -T -v "$PWD/validation:/code/validation" -v "$PWD/config:/code/config" api python /code/validation/test78_account.py

1. A name is changed, trimmed and squeezed; `/auth/me` shows it; an empty or 121-character name is refused (422); not logged in is 401.
2. The email cannot be changed through it, and another person's name is untouched.
3. The password change needs the current password (403 when wrong) and a strong new one (422), then the old password stops working.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
sys.path.insert(0, str(Path(__file__).parent))

from fastapi.testclient import TestClient  # noqa: E402
from sqlalchemy import create_engine, text  # noqa: E402

import authkit  # noqa: E402
from app import config  # noqa: E402
from app.main import app  # noqa: E402

owner = create_engine(config.MIGRATION_DATABASE_URL)
failed = []


def check(ok, what):
    print(("PASS " if ok else "FAIL ") + what)
    if not ok:
        failed.append(what)


try:
    a, b = authkit.new_user(owner, "acct-a", "Ann Original"), authkit.new_user(owner, "acct-b", "Bo Bystander")
    ca = a.client()
    r = ca.put("/auth/me", json={"name": "  Ann   Changed  "})
    check(r.status_code == 200 and r.json()["name"] == "Ann Changed", "a name is trimmed and squeezed")
    with owner.connect() as c:
        events = c.execute(text("select count(*) from platform_events where event = 'profile.updated' and actor_user_id = :id"), {"id": a.id}).scalar_one()
    check(events == 1, "a successful name change writes one platform audit event")
    check(ca.get("/auth/me").json()["name"] == "Ann Changed", "/auth/me shows the new name")
    check(ca.put("/auth/me", json={"name": "   "}).status_code == 422, "an empty name is refused")
    check(ca.put("/auth/me", json={"name": "x" * 121}).status_code == 422, "a 121-character name is refused")
    check(TestClient(app, headers={"Origin": authkit.ORIGIN}).put("/auth/me", json={"name": "Nobody"}).status_code == 401, "not logged in is 401")
    ca.put("/auth/me", json={"name": "Ann Changed", "email": "stolen@authkit.invalid"})
    with owner.begin() as c:
        email = c.execute(text("select email from users where id = :i"), {"i": a.id}).scalar()
        other = c.execute(text("select name from users where id = :i"), {"i": b.id}).scalar()
    check(email == a.email, "the email is not changed through this call")
    check(other == "Bo Bystander", "another person's name is untouched")

    NEW = "another long throwaway passphrase 77"
    check(ca.post("/auth/password/change", json={"current_password": "wrong wrong wrong wrong", "new_password": NEW}).status_code == 403, "a wrong current password is refused")
    check(ca.post("/auth/password/change", json={"current_password": authkit.PASSWORD, "new_password": "short"}).status_code == 422, "a weak new password is refused")
    check(ca.post("/auth/password/change", json={"current_password": authkit.PASSWORD, "new_password": NEW}).status_code == 200, "the password changes")
    check(TestClient(app, headers={"Origin": authkit.ORIGIN}).post("/auth/login", json={"email": a.email, "password": authkit.PASSWORD}).status_code == 401, "the old password stops working")
    check(TestClient(app, headers={"Origin": authkit.ORIGIN}).post("/auth/login", json={"email": a.email, "password": NEW}).status_code == 200, "the new one works")
finally:
    authkit.remove_users(owner)

print("\nFAILED: " + ", ".join(failed) if failed else "\nALL PASS")
sys.exit(1 if failed else 0)
