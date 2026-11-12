"""Restore check: load the newest dump into database fyp_restore and compare it with the live data.

  docker compose run --rm backup restore-check
1. drop/create fyp_restore, pg_restore the newest snapshot's db.dump into it
2. row count of every table, fyp (live) vs fyp_restore
3. every key+size in the snapshot's objects.tsv: present in the live bucket with the same size, and present in the
   backed-up objects/ folder with the same size
Rows added after the backup show up as differences; run it right after a backup for an exact match.
Exit code 0 only if everything matches.
"""
import os
import subprocess
import sys

from backup_s3 import client, list_keys

B = sys.argv[1] if len(sys.argv) > 1 else "/backups"


def psql(db, sql):
    r = subprocess.run(["psql", "-h", os.environ["PGHOST"], "-U", os.environ["PGUSER"], "-d", db, "-At", "-c", sql],
                       capture_output=True, text=True)
    if r.returncode:
        sys.exit(f"psql failed on {db}: {r.stderr}")
    return r.stdout.strip()


def counts(db):
    tables = psql(db, "select tablename from pg_tables where schemaname='public' order by 1").split()
    return {t: int(psql(db, f'select count(*) from public."{t}"')) for t in tables}


snaps = sorted(d for d in os.listdir(f"{B}/snapshots") if not d.endswith(".partial"))
if not snaps:
    sys.exit("no snapshot found")
snap = f"{B}/snapshots/{snaps[-1]}"
print(f"snapshot: {snaps[-1]}")

psql("postgres", "drop database if exists fyp_restore")
psql("postgres", "create database fyp_restore")
r = subprocess.run(["pg_restore", "--no-owner", "-h", os.environ["PGHOST"], "-U", os.environ["PGUSER"],
                    "-d", "fyp_restore", f"{snap}/db.dump"], capture_output=True, text=True)
if r.returncode:
    sys.exit(f"pg_restore failed: {r.stderr}")

ok = True
live, rest = counts("fyp"), counts("fyp_restore")
print(f"{'table':28}{'live':>10}{'restored':>10}")
for t in sorted(set(live) | set(rest)):
    same = live.get(t) == rest.get(t)
    ok &= same
    print(f"{t:28}{live.get(t, '-'):>10}{rest.get(t, '-'):>10}  {'ok' if same else 'DIFFERENT'}")

bucket = list_keys(client())
backed = {}
with open(f"{snap}/objects.tsv", encoding="utf-8") as f:
    for line in f:
        size, key = line.rstrip("\n").split("\t", 1)
        backed[key] = int(size)
differ_live = [k for k, s in backed.items() if bucket.get(k) != s]
bad_copy = []
for k, s in backed.items():
    p = os.path.join(B, "objects", *k.split("/"))
    if not (os.path.isfile(p) and os.path.getsize(p) == s):
        bad_copy.append(k)
newer = [k for k in bucket if k not in backed]
print(f"objects: {len(backed)} backed up, {len(bucket)} in bucket; "
      f"{len(differ_live)} differ from the live bucket, {len(bad_copy)} missing or wrong size in the backup copy, "
      f"{len(newer)} newer than the backup")
for k in (differ_live + bad_copy)[:10]:
    print("  ", k)
ok &= not differ_live and not bad_copy
print("RESTORE CHECK:", "OK" if ok else "MISMATCH")
sys.exit(0 if ok else 1)
