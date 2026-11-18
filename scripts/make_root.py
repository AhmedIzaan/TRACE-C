"""Make an existing account a platform root (or take it away). The only way to set `users.is_platform_root`: it runs as the
database owner (MIGRATION_DATABASE_URL); the app role has no privilege on that column, so no API can do it (T1.4).

    docker compose run --rm --no-deps -v "$PWD/scripts:/code/scripts" api python /code/scripts/make_root.py <email>
    ... make_root.py <email> --remove
    ... make_root.py <email> --reset-mfa     # forget the root's second factor and recovery codes; it enrols again at its next login

The account must exist already (sign up or be invited, verify the email). A root has no role in any county; it creates
counties and sees usage at /platform, and opens a county only inside a support grant. The change is written to the platform
audit log (`root.promoted` / `root.removed` / `mfa.reset`, no actor: it was done on the database).

`--reset-mfa` (T1.8) is the only way to turn a root's two-factor sign-in off (the API has no such call): it deletes the TOTP secret and
the recovery codes and clears `mfa_at` on the account's sessions, so the next request is `mfa_setup_required` until it enrols again.
Use it when the phone is lost and the recovery codes too, after confirming who is asking.
"""
import sys

sys.path.insert(0, "/code/backend")

from sqlalchemy import create_engine, text  # noqa: E402

from app import config  # noqa: E402


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    remove, reset = "--remove" in argv, "--reset-mfa" in argv
    if len(args) != 1 or not set(argv) <= {args[0], "--remove", "--reset-mfa"} or (remove and reset):
        raise SystemExit(__doc__)
    email = args[0].strip().lower()
    with create_engine(config.MIGRATION_DATABASE_URL).begin() as c:
        user = c.execute(text("select id, is_platform_root from users where email = :e"), {"e": email}).first()
        if user is None:
            raise SystemExit(f"No account with the email {email}. Sign up first.")
        if reset:
            if not user.is_platform_root:
                raise SystemExit(f"{email} is not a platform root.")
            had = c.execute(text("delete from user_mfa where user_id = :i"), {"i": user.id}).rowcount
            c.execute(text("delete from mfa_recovery_codes where user_id = :i"), {"i": user.id})
            c.execute(text("update sessions set mfa_at = null where user_id = :i"), {"i": user.id})
            c.execute(text("insert into platform_events (id, event, target, payload) values (gen_random_uuid()::text, 'mfa.reset', :t, '{}')"),
                      {"t": f"user:{user.id}"})
            print(f"Two-factor sign-in of {email} {'was reset' if had else 'was not set up'}; it enrols again at its next login.")
            return
        if user.is_platform_root == (not remove):
            print(f"{email} is already {'a platform root' if not remove else 'not a platform root'}.")
            return
        c.execute(text("update users set is_platform_root = :r where id = :i"), {"r": not remove, "i": user.id})
        c.execute(text("insert into platform_events (id, event, target, payload) values (gen_random_uuid()::text, :e, :t, '{}')"),
                  {"e": "root.removed" if remove else "root.promoted", "t": f"user:{user.id}"})
        print(f"{email} {'is no longer' if remove else 'is now'} a platform root.")


if __name__ == "__main__":
    main(sys.argv[1:])
