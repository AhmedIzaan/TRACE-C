#!/bin/bash
# Run on the server, with the new code already unpacked in ~/tracec-new (the deploy workflow does that). Saves the database, keeps the previous
# code and images for a rollback, then runs ~/deploy.sh (swap, build, start, health check, automatic rollback).
# The workflow starts it detached (nohup) and watches ~/deploy.state (`done` or `failed`), so a dropped SSH session cannot stop it.
set -euo pipefail
cd ~
stamp=$(date +%Y%m%d-%H%M)
[ -d tracec-new ] && [ -d tracec ] || { echo "need ~/tracec and ~/tracec-new"; exit 1; }
(cd tracec && docker compose exec -T db pg_dump -U fyp fyp | gzip > ~/db-before-update-$stamp.sql.gz)
# keep the last two database dumps and the last previous code folder
ls -1t ~/db-before-update-*.sql.gz | tail -n +3 | xargs -r rm -f
[ -d tracec-old ] && { rm -rf tracec-old-prev; mv tracec-old tracec-old-prev; }
for s in api web worker scheduler; do docker tag tracec-$s:latest tracec-$s:before-update 2>/dev/null || true; done
sed -i 's/before-[0-9]\{8\}/before-update/' ~/deploy.sh
rm -f ~/deploy.state
bash ~/deploy.sh
[ "$(cat ~/deploy.state 2>/dev/null)" = done ] && rm -rf tracec-old-prev
