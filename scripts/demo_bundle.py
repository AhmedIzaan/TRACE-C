"""Share this machine's demo (accounts, projects, extraction results, uploaded files, cache) with a co-founder as one zip file.

    python scripts/demo_bundle.py export                     # makes output/demo_bundle-<date>.zip
    python scripts/demo_bundle.py export --with-held-out     # also keeps the held-out sample project (Tide) in the bundle
    python scripts/demo_bundle.py import <bundle.zip>        # replaces this machine's local database, files and cache with the bundle's

What a bundle holds: a dump of the database, every object in the file store (the PDFs and page previews), the `cache/` folder (Gemini answers, OCR) without the
dev mail and the old login file, and a manifest. It holds no secrets: the demo accounts are local `@demo.invalid` accounts, and `import` gives them one known password
(`--password` to choose another). The sample PDFs stay out of git, so the zip is shared by hand (a drive link).

Needs Docker with this repo's compose services, and Python 3 on the host (standard library only). Import replaces everything in the local database: it asks first.
"""
import argparse
import json
import shutil
import subprocess
import sys
import tempfile
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HELD_OUT = ["%Tide at Wylder%"]            # project names (SQL ILIKE) kept out of a bundle unless --with-held-out: the sample that is only used for final checks
DEFAULT_PASSWORD = "Trace-C-demo-2026"     # a known password for the local demo accounts; they exist on local machines only, never use it on a real deployment
SKIP_CACHE = {"mail", "demo_logins.txt"}   # dev mail files hold reset links; the login file holds this machine's password
TMP_DB = "fyp_bundle_tmp"


def sh(*args, stdin=None, stdout=None, check=True, quiet=False):
    if not quiet:
        print("  $", " ".join(str(a) for a in args)[:150])
    return subprocess.run([str(a) for a in args], cwd=ROOT, stdin=stdin, stdout=stdout, check=check)


def psql(sql, db="fyp"):
    out = subprocess.run(["docker", "compose", "exec", "-T", "db", "psql", "-U", "fyp", "-d", db, "-Atc", sql], cwd=ROOT, check=True, capture_output=True, text=True)
    return [line for line in out.stdout.splitlines() if line.strip()]


def wait_db():
    for _ in range(60):
        if subprocess.run(["docker", "compose", "exec", "-T", "db", "pg_isready", "-U", "fyp"], cwd=ROOT, capture_output=True).returncode == 0:
            return
        time.sleep(2)
    sys.exit("The database did not come up.")


def container_script(work, *args):
    """Run scripts/demo_bundle_objects.py in the api image with the work folder mounted at /bundle."""
    sh("docker", "compose", "run", "--rm", "--no-deps", "-T", "-v", f"{Path(work).as_posix()}:/bundle", "-v", f"{(ROOT / 'scripts').as_posix()}:/code/scripts:ro",
       "api", "python", "/code/scripts/demo_bundle_objects.py", *args)


def pg_dump(db, dest):
    with open(dest, "wb") as f:
        sh("docker", "compose", "exec", "-T", "db", "pg_dump", "-U", "fyp", "-Fc", db, stdout=f)


def pg_restore(db, dump):
    sh("docker", "compose", "cp", dump, "db:/tmp/bundle.dump")
    sh("docker", "compose", "exec", "-T", "db", "pg_restore", "-U", "fyp", "-d", db, "--no-owner", "--role=fyp", "/tmp/bundle.dump")
    sh("docker", "compose", "exec", "-T", "db", "rm", "-f", "/tmp/bundle.dump", quiet=True)


def sql_list(patterns):
    return "array[" + ",".join("'" + p.replace("'", "''") + "'" for p in patterns) + "]"


def export(args):
    wait_db()
    held_out = [] if args.with_held_out else list(args.exclude_project or HELD_OUT)
    work = Path(tempfile.mkdtemp(prefix="demo_bundle_", dir=ROOT / "output" if (ROOT / "output").is_dir() else None))
    (work / "objects").mkdir()
    print(f"Working in {work}")
    try:
        print("1/5 database")
        full = work / "full.dump"
        pg_dump("fyp", full)
        head = psql("select version_num from alembic_version")[0]
        exclude_keys = set()
        if held_out:
            print(f"    leaving out the projects matching {held_out}")
            psql(f"drop database if exists {TMP_DB} with (force)", db="postgres")
            psql(f"create database {TMP_DB} owner fyp", db="postgres")
            pg_restore(TMP_DB, full)
            pick = f"p.name ilike any({sql_list(held_out)})"
            left_out = psql(f"select name from projects p where {pick}", db=TMP_DB)
            gone = set(psql(f"select f.object_key from files f join projects p on p.id = f.project_id where {pick} union select pg.preview_key from pages pg join projects p on p.id = pg.project_id where {pick}", db=TMP_DB))
            psql(f"delete from projects p where {pick}", db=TMP_DB)
            kept = set(psql("select object_key from files union select preview_key from pages", db=TMP_DB))
            exclude_keys = {k for k in gone if k and k not in kept}
            projects = psql("select name from projects order by created_at", db=TMP_DB)
            pg_dump(TMP_DB, work / "db.dump")
            psql(f"drop database {TMP_DB} with (force)", db="postgres")
            full.unlink()
        else:
            left_out = []
            projects = psql("select name from projects order by created_at")
            full.rename(work / "db.dump")

        print("2/5 files in the object store")
        (work / "exclude_keys.txt").write_text("\n".join(sorted(exclude_keys)), encoding="utf-8")
        container_script(work, "export", "/bundle/objects", "--exclude", "/bundle/exclude_keys.txt")
        (work / "exclude_keys.txt").unlink()

        print("3/5 cache")
        cache = ROOT / "cache"
        if cache.is_dir():
            for item in cache.iterdir():
                if item.name in SKIP_CACHE:
                    continue
                dest = work / "cache" / item.name
                shutil.copytree(item, dest) if item.is_dir() else (dest.parent.mkdir(exist_ok=True), shutil.copy2(item, dest))

        print("4/5 manifest")
        commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=ROOT, capture_output=True, text=True).stdout.strip()
        (work / "manifest.json").write_text(json.dumps({
            "made": datetime.now(timezone.utc).isoformat(timespec="seconds"), "git_commit": commit, "migration_head": head,
            "held_out_left_out": left_out, "projects": projects, "password_note": "import sets the demo accounts' password; see scripts/demo_bundle.py",
        }, indent=2), encoding="utf-8")

        print("5/5 zip")
        out_dir = Path(args.out) if args.out else (ROOT / "output")
        out_dir.mkdir(exist_ok=True)
        zip_path = out_dir / f"demo_bundle-{datetime.now().strftime('%Y%m%d-%H%M')}.zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
            for path in sorted(p for p in work.rglob("*") if p.is_file()):
                z.write(path, path.relative_to(work).as_posix())
        print(f"\nDone: {zip_path} ({zip_path.stat().st_size / 1048576:.0f} MB)")
        print("Projects in it:", "; ".join(projects))
        if left_out:
            print("Left out:", "; ".join(left_out))
    finally:
        shutil.rmtree(work, ignore_errors=True)


def import_(args):
    zip_path = Path(args.bundle)
    if not zip_path.is_file():
        sys.exit(f"No such file: {zip_path}")
    with zipfile.ZipFile(zip_path) as z:
        manifest = json.loads(z.read("manifest.json"))
    migrations = list((ROOT / "backend" / "migrations" / "versions").glob(f"{manifest['migration_head']}_*.py"))
    if not migrations:
        sys.exit(f"This bundle was made with a newer version of the code (database version {manifest['migration_head']}). Run `git pull` first, then import again.")
    print(f"Bundle from {manifest['made']} (code {manifest['git_commit']}). Projects: {'; '.join(manifest['projects'])}")
    if not args.yes and input("This REPLACES the local database, stored files and cache of this machine's TRACE-C setup. Type yes to go on: ").strip().lower() != "yes":
        sys.exit("Cancelled.")
    work = Path(tempfile.mkdtemp(prefix="demo_import_", dir=ROOT / "output" if (ROOT / "output").is_dir() else None))
    try:
        print("1/6 unpacking")
        with zipfile.ZipFile(zip_path) as z:
            z.extractall(work)
        print("2/6 services")
        sh("docker", "compose", "up", "-d", "db", "redis", "storage")
        wait_db()
        sh("docker", "compose", "stop", "api", "worker", "scheduler", "backup", check=False)
        print("3/6 database")
        psql("do $$ begin if not exists (select from pg_roles where rolname = 'fyp_app') then create role fyp_app login password 'fyp_app'; end if; end $$", db="postgres")
        psql("drop database if exists fyp with (force)", db="postgres")
        psql("create database fyp owner fyp", db="postgres")
        pg_restore("fyp", work / "db.dump")
        print("4/6 stored files")
        sh("docker", "compose", "up", "-d", "api")      # the api image runs the migrations on start and has the storage client
        container_script(work, "import", "/bundle/objects")
        print("5/6 cache")
        if (work / "cache").is_dir():
            shutil.copytree(work / "cache", ROOT / "cache", dirs_exist_ok=True)
        print("6/6 demo accounts")
        container_script(work, "set-password", args.password)
        (ROOT / "cache").mkdir(exist_ok=True)
        (ROOT / "cache" / "demo_logins.txt").write_text(
            f"Demo county logins (password is the same for all of them)\npassword: {args.password}\n"
            "Dana Applicant: demo-applicant@demo.invalid\nSam Reviewer: demo-reviewer@demo.invalid\nLee Lead: demo-lead@demo.invalid\nAda Admin: demo-admin@demo.invalid\n", encoding="utf-8")
        sh("docker", "compose", "up", "-d")
        print(f"\nDone. Applicant: http://localhost:3002/demo/login   Staff: http://localhost:3002/login\nPassword for all three demo accounts: {args.password}")
        print("If the app is not running yet: cd frontend; npm install; NEXT_PUBLIC_API_URL=http://localhost:8002 NEXT_DIST_DIR=.next-3002 npx next dev -p 3002  (see docs/RUNNING.md)")
    finally:
        shutil.rmtree(work, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("export", help="make a bundle zip from this machine's demo")
    e.add_argument("--out", help="folder for the zip (default: output/)")
    e.add_argument("--with-held-out", action="store_true", help="keep the held-out sample project in the bundle")
    e.add_argument("--exclude-project", action="append", help="project name pattern (SQL ILIKE) to leave out; repeatable; replaces the default held-out list")
    i = sub.add_parser("import", help="load a bundle into this machine")
    i.add_argument("bundle")
    i.add_argument("--password", default=DEFAULT_PASSWORD, help="password to give the demo accounts")
    i.add_argument("--yes", action="store_true", help="do not ask before replacing local data")
    args = ap.parse_args()
    export(args) if args.cmd == "export" else import_(args)


if __name__ == "__main__":
    main()
