"""Make an existing account a platform root (or take it away). The only way to set `users.is_platform_root`: it runs as the
database owner (MIGRATION_DATABASE_URL); the app role has no privilege on that column, so no API can do it (T1.4).

    docker compose run --rm --no-deps -v "$PWD/scripts:/code/scripts" api python /code/scripts/make_root.py <email>
    ... make_root.py <email> --remove

The account must exist already (sign up or be invited, verify the email). A root has no role in any county; it creates
counties and sees usage at /platform, and opens a county only inside a support grant. The change is written to the platform
audit log (`root.promoted` / `root.removed`, no actor: it was done on the database).
"""
import sys

sys.path.insert(0, "/code/backend")

from sqlalchemy import create_engine, text  # noqa: E402

from app import config  # noqa: E402


def main(argv):
    args = [a for a in argv if not a.startswith("--")]
    remove = "--remove" in argv
    if len(args) != 1 or not set(argv) <= {args[0], "--remove"}:
        raise SystemExit(__doc__)
    email = args[0].strip().lower()
    with create_engine(config.MIGRATION_DATABASE_URL).begin() as c:
        user = c.execute(text("select id, is_platform_root from users where email = :e"), {"e": email}).first()
        if user is None:
            raise SystemExit(f"No account with the email {email}. Sign up first.")
        if user.is_platform_root == (not remove):
            print(f"{email} is already {'a platform root' if not remove else 'not a platform root'}.")
            return
        c.execute(text("update users set is_platform_root = :r where id = :i"), {"r": not remove, "i": user.id})
        c.execute(text("insert into platform_events (id, event, target, payload) values (gen_random_uuid()::text, :e, :t, '{}')"),
                  {"e": "root.removed" if remove else "root.promoted", "t": f"user:{user.id}"})
        print(f"{email} {'is no longer' if remove else 'is now'} a platform root.")


if __name__ == "__main__":
    main(sys.argv[1:])
