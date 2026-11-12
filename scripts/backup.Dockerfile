# Backup image: Postgres 17 client tools (pg_dump, pg_restore, psql) plus boto3 for the S3 bucket.
FROM postgres:17
RUN apt-get update && apt-get install -y --no-install-recommends python3-boto3 && rm -rf /var/lib/apt/lists/*
