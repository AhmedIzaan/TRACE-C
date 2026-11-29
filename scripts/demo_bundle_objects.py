"""The part of `scripts/demo_bundle.py` that runs inside the api container (it has boto3, the storage keys and the database URLs).

    export <dir> [--exclude <file of keys>]   download every object of the bucket (except the listed keys) into <dir>, one file per key
    import <dir>                              upload every file under <dir> to the bucket, the path being the key
    set-password <password>                   give every @demo.invalid account this password; end their sessions

Not meant to be run by hand: `python scripts/demo_bundle.py export|import` calls it.
"""
import os
import sys
from pathlib import Path

for p in ("/code/backend", str(Path(__file__).resolve().parents[1] / "backend")):
    if Path(p).is_dir():
        sys.path.insert(0, p)


def export(target, exclude_file=None):
    from app import config, storage
    skip = set(Path(exclude_file).read_text(encoding="utf-8").split()) if exclude_file else set()
    client, target = storage.client(), Path(target)
    done = skipped = size = 0
    for page in client.get_paginator("list_objects_v2").paginate(Bucket=config.S3_BUCKET):
        for obj in page.get("Contents", []):
            key = obj["Key"]
            if key in skip:
                skipped += 1
                continue
            out = target / key
            out.parent.mkdir(parents=True, exist_ok=True)
            client.download_file(config.S3_BUCKET, key, str(out))
            done += 1
            size += obj["Size"]
    print(f"objects exported: {done} ({size / 1048576:.0f} MB), left out: {skipped}")


def import_(source):
    from app import config, storage
    client, source = storage.client(), Path(source)
    done = size = 0
    for path in sorted(p for p in source.rglob("*") if p.is_file()):
        key = path.relative_to(source).as_posix()
        client.upload_file(str(path), config.S3_BUCKET, key)
        done += 1
        size += path.stat().st_size
    print(f"objects imported: {done} ({size / 1048576:.0f} MB)")


def set_password(password):
    from sqlalchemy import create_engine, text
    from app import auth, config
    owner = create_engine(config.MIGRATION_DATABASE_URL)
    with owner.begin() as c:
        rows = c.execute(text("update users set password_hash = :h where email like '%@demo.invalid' returning email"), {"h": auth.hash_password(password)}).all()
        sessions = c.execute(text("delete from sessions")).rowcount
    print(f"demo accounts with the new password: {len(rows)}; sessions ended: {sessions}")


if __name__ == "__main__":
    mode, *rest = sys.argv[1:]
    if mode == "export":
        export(rest[0], rest[rest.index("--exclude") + 1] if "--exclude" in rest else None)
    elif mode == "import":
        import_(rest[0])
    elif mode == "set-password":
        set_password(rest[0])
    else:
        sys.exit(__doc__)
