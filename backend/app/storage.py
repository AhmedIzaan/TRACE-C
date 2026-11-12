"""Object storage (S3 API; MinIO in development). The database keeps only keys."""
import boto3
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
