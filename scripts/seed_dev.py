"""Create the dev login: a county admin in the demo county (idempotent).

    docker compose run --rm --no-deps -v "$PWD/scripts:/code/scripts" api python /code/scripts/seed_dev.py

Email and password are DEV_ADMIN_EMAIL / DEV_ADMIN_PASSWORD (backend/dev.env). Running it again resets the password to that
value and makes sure the membership is active. Refuses to run when COOKIE_SECURE is on (a production-like setup).
"""
import os
import sys

sys.path.insert(0, "/code/backend")

from sqlalchemy import select  # noqa: E402

from app import auth, config  # noqa: E402
from app.db import Session, jurisdiction_id_for, use_jurisdiction  # noqa: E402
from app.models import Membership, User, now  # noqa: E402


def main():
    if config.COOKIE_SECURE:
        raise SystemExit("Refusing to seed a dev login: COOKIE_SECURE is on (production-like).")
    email, password = os.environ.get("DEV_ADMIN_EMAIL", "").strip().lower(), os.environ.get("DEV_ADMIN_PASSWORD", "")
    if not email or not password:
        raise SystemExit("Set DEV_ADMIN_EMAIL and DEV_ADMIN_PASSWORD (backend/dev.env).")
    problem = auth.password_problem(password, email)
    if problem:
        raise SystemExit(f"DEV_ADMIN_PASSWORD refused: {problem}")
    demo = jurisdiction_id_for("demo")
    if demo is None:
        raise SystemExit("No jurisdiction with slug 'demo'.")
    with use_jurisdiction(demo), Session() as session:
        user = session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, name="Demo County Admin", password_hash=auth.hash_password(password), email_verified_at=now())
            session.add(user)
            session.flush()
            print("created user", email)
        else:
            user.password_hash, user.disabled_at = auth.hash_password(password), None
            user.email_verified_at = user.email_verified_at or now()
            print("updated user", email)
        member = session.scalar(select(Membership).where(Membership.user_id == user.id, Membership.ended_at.is_(None)))
        if member is None:
            session.add(Membership(user_id=user.id, role="county_admin"))
            print("added county_admin membership in demo")
        elif member.role != "county_admin":
            member.role, member.limits = "county_admin", {}
            print("membership set to county_admin")
        session.commit()


if __name__ == "__main__":
    main()
