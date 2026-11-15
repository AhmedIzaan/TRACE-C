"""Object storage (S3 API; MinIO in development). The database keeps only keys."""
import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

from . import config

_client = None


def client():
    global _client
    if _client is None:
        _client = boto3.client("s3", endpoint_url=config.S3_ENDPOINT, aws_access_key_id=config.S3_ACCESS_KEY,
                               aws_secret_access_key=config.S3_SECRET_KEY, region_name="us-east-1")
        try:
            _client.head_bucket(Bucket=config.S3_BUCKET)
        except ClientError:
            _client.create_bucket(Bucket=config.S3_BUCKET)
    return _client


_public = None


def public_client():
    """A client that signs URLs for the address browsers reach storage at (config.S3_PUBLIC_ENDPOINT); it makes no requests itself."""
    global _public
    if _public is None:
        _public = boto3.client("s3", endpoint_url=config.S3_PUBLIC_ENDPOINT, aws_access_key_id=config.S3_ACCESS_KEY,
                               aws_secret_access_key=config.S3_SECRET_KEY, region_name="us-east-1",
                               config=BotoConfig(signature_version="s3v4", s3={"addressing_style": "path"}))
    return _public


def upload_url(key, content_type="application/pdf", seconds=None):
    """A signed PUT URL for one object (T3.4). The browser must send the same Content-Type header."""
    client()      # makes sure the bucket exists
    return public_client().generate_presigned_url("put_object", Params={"Bucket": config.S3_BUCKET, "Key": key, "ContentType": content_type},
                                                  ExpiresIn=seconds or config.UPLOAD_URL_SECONDS, HttpMethod="PUT")


def size_of(key):
    """The object's size in bytes, or None when there is none."""
    try:
        return client().head_object(Bucket=config.S3_BUCKET, Key=key)["ContentLength"]
    except ClientError:
        return None


def copy(src, dst):
    client().copy_object(Bucket=config.S3_BUCKET, Key=dst, CopySource={"Bucket": config.S3_BUCKET, "Key": src})


def incoming_key(file_id):
    """Where a direct upload lands before the worker checks it and files it under its content (files/<sha256>)."""
    return f"incoming/{file_id}"


def put(key, data, content_type="application/pdf"):
    client().put_object(Bucket=config.S3_BUCKET, Key=key, Body=data, ContentType=content_type)


def file_key(sha256):
    """Uploaded originals are stored once per content: files/<sha256>."""
    return f"files/{sha256}"


def exists(key):
    try:
        client().head_object(Bucket=config.S3_BUCKET, Key=key)
        return True
    except ClientError:
        return False


def get(key):
    return client().get_object(Bucket=config.S3_BUCKET, Key=key)["Body"].read()


def delete(key):
    client().delete_object(Bucket=config.S3_BUCKET, Key=key)


def delete_prefix(prefix):
    """Delete every object whose key starts with prefix (e.g. a file's page previews)."""
    pages = client().get_paginator("list_objects_v2").paginate(Bucket=config.S3_BUCKET, Prefix=prefix)
    for page in pages:
        keys = [{"Key": o["Key"]} for o in page.get("Contents", [])]
        for i in range(0, len(keys), 1000):
            client().delete_objects(Bucket=config.S3_BUCKET, Delete={"Objects": keys[i:i + 1000]})


def purge_abandoned_uploads():
    """Scheduler task (T3.4): remove direct uploads started more than UPLOAD_ABANDON_HOURS ago and never completed (the row and any
    bytes that arrived), county by county (files are county rows)."""
    from datetime import timedelta

    from sqlalchemy import select, text

    from .db import Session, use_jurisdiction
    from .models import SubmittedFile, now
    removed = 0
    with Session() as session:
        counties = [r[0] for r in session.execute(text("SELECT id FROM jurisdictions")).all()]
    for county in counties:
        with use_jurisdiction(county), Session() as session:
            old = session.scalars(select(SubmittedFile).where(SubmittedFile.status == "uploading",
                                                              SubmittedFile.uploaded_at < now() - timedelta(hours=config.UPLOAD_ABANDON_HOURS))).all()
            for row in old:
                if row.object_key:
                    delete(row.object_key)
                session.delete(row)
            session.commit()
            removed += len(old)
    return removed
