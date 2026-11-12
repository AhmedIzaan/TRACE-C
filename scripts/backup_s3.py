"""Bucket helpers for the backup job: mirror the S3 bucket to a folder, list keys with sizes.

  python3 backup_s3.py sync <objects_dir> <deleted_dir> <manifest_file>
Copies new or changed objects into <objects_dir>. Keys that vanished from the bucket are moved into
<deleted_dir>/<date>/ (not erased). Writes "<size>\t<key>" for every live key to <manifest_file>.
"""
import datetime
import os
import shutil
import sys

import boto3

BUCKET = os.environ.get("S3_BUCKET", "submissions")


def client():
    return boto3.client("s3", endpoint_url=os.environ["S3_ENDPOINT"], aws_access_key_id=os.environ["S3_ACCESS_KEY"],
                        aws_secret_access_key=os.environ["S3_SECRET_KEY"], region_name="us-east-1")


def list_keys(s3):
    """{key: size} for every object in the bucket."""
    out = {}
    for page in s3.get_paginator("list_objects_v2").paginate(Bucket=BUCKET):
        for o in page.get("Contents", []):
            out[o["Key"]] = o["Size"]
    return out


def sync(objects_dir, deleted_dir, manifest):
    s3 = client()
    live = list_keys(s3)
    copied = 0
    for key, size in live.items():
        path = os.path.join(objects_dir, *key.split("/"))
        if os.path.isfile(path) and os.path.getsize(path) == size:
            continue
        os.makedirs(os.path.dirname(path), exist_ok=True)
        s3.download_file(BUCKET, key, path)
        copied += 1
    moved = 0
    day = datetime.date.today().isoformat()
    for root, _, files in os.walk(objects_dir):
        for name in files:
            path = os.path.join(root, name)
            key = os.path.relpath(path, objects_dir).replace(os.sep, "/")
            if key not in live:
                dest = os.path.join(deleted_dir, day, *key.split("/"))
                os.makedirs(os.path.dirname(dest), exist_ok=True)
                shutil.move(path, dest)
                moved += 1
    with open(manifest, "w", encoding="utf-8", newline="\n") as f:
        for key in sorted(live):
            f.write(f"{live[key]}\t{key}\n")
    print(f"objects: {len(live)} keys, {sum(live.values()) / 1e6:.1f} MB; {copied} copied, {moved} moved to deleted/")


if __name__ == "__main__":
    if len(sys.argv) != 5 or sys.argv[1] != "sync":
        sys.exit(__doc__)
    sync(*sys.argv[2:])
