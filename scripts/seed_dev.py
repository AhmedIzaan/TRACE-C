"""Create the dev logins: a county admin in the demo county, and a platform root (idempotent).

    docker compose run --rm --no-deps -v "$PWD/scripts:/code/scripts" api python /code/scripts/seed_dev.py

Email and password are DEV_ADMIN_EMAIL / DEV_ADMIN_PASSWORD (backend/dev.env). Running it again resets the password to that
value and makes sure the membership is active. When DEV_ROOT_EMAIL / DEV_ROOT_PASSWORD are set it also makes a platform root
(T1.4; the account has no county role; the flag is set as the database owner, like scripts/make_root.py). With DEV_ROOT_TOTP_SECRET
(a base32 secret, dev only) it also turns the root's two-factor sign-in on with that fixed secret (T1.8), so scripts and tests can compute
its codes: `from app import mfa; mfa.code_for(secret, mfa.current_step())`. Without it the root enrols itself at its first login
(it gets `mfa_setup_required`). Refuses to run when
COOKIE_SECURE is on (a production-like setup).
"""
import os
import re
import sys

sys.path.insert(0, "/code/backend")

from sqlalchemy import create_engine, select, text  # noqa: E402

from app import auth, config, mfa  # noqa: E402
from app.db import Session, jurisdiction_id_for, use_jurisdiction  # noqa: E402
from app.models import Membership, User, now  # noqa: E402


def seed_root():
    email, password = os.environ.get("DEV_ROOT_EMAIL", "").strip().lower(), os.environ.get("DEV_ROOT_PASSWORD", "")
    if not email or not password:
        print("DEV_ROOT_EMAIL / DEV_ROOT_PASSWORD not set: no platform root made")
        return
    problem = auth.password_problem(password, email)
    if problem:
        raise SystemExit(f"DEV_ROOT_PASSWORD refused: {problem}")
    with Session() as session:
        user = session.scalar(select(User).where(User.email == email))
        if user is None:
            user = User(email=email, name="Platform Root (dev)", password_hash=auth.hash_password(password), email_verified_at=now())
            session.add(user)
            print("created user", email)
        else:
            user.password_hash, user.disabled_at = auth.hash_password(password), None
            user.email_verified_at = user.email_verified_at or now()
            print("updated user", email)
        session.commit()
        user_id = user.id
    with create_engine(config.MIGRATION_DATABASE_URL).begin() as c:        # the owner: the app role cannot set the flag
        done = c.execute(text("update users set is_platform_root = true where id = :i and not is_platform_root"), {"i": user_id}).rowcount
        if done:
            c.execute(text("insert into platform_events (id, event, target, payload) values (gen_random_uuid()::text, 'root.promoted', :t, '{}')"),
                      {"t": f"user:{user_id}"})
            print("made", email, "a platform root")
        secret = os.environ.get("DEV_ROOT_TOTP_SECRET", "").strip().replace(" ", "").upper()
        if secret:
            if not re.fullmatch(r"[A-Z2-7]{16,}", secret) or len(secret) % 8:
                raise SystemExit("DEV_ROOT_TOTP_SECRET must be base32: letters A-Z and digits 2-7, 16 or more, a multiple of 8 long (e.g. 32)")
            known = c.execute(text("select secret_enc, enabled_at from user_mfa where user_id = :i"), {"i": user_id}).first()
            if known is not None and known.enabled_at is not None and mfa.decrypt(known.secret_enc) == secret:
                print("two-factor of", email, "already on with the dev secret")
            else:
                c.execute(text("delete from user_mfa where user_id = :i"), {"i": user_id})
                c.execute(text("insert into user_mfa (user_id, secret_enc, enabled_at, last_step) values (:i, :s, now(), 0)"),
                          {"i": user_id, "s": mfa.encrypt(secret)})
                print("two-factor of", email, "turned on with DEV_ROOT_TOTP_SECRET (no recovery codes in dev: reset with make_root.py --reset-mfa)")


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
    seed_root()


if __name__ == "__main__":
    main()
