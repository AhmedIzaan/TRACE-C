#!/bin/bash
# Update the demo server from GitHub. Run on the instance, in ~/tracec (a git checkout with a read-only deploy key):
#   bash deploy/aws/pull-deploy.sh [branch]        (default: the branch checked out now)
# Saves the database, pulls the branch, rebuilds and restarts, checks the site, and goes back to the previous commit if anything fails.
# Server-only files (.env, deploy/aws/s3.json, cache/) are git-ignored, so a pull never touches them.
set -uo pipefail
cd "$(dirname "$0")/../.."
log() { echo "== $(date +%H:%M:%S) $*"; }
fail() { log "FAILED: $*"; echo failed > ~/deploy.state; exit 1; }

branch="${1:-$(git rev-parse --abbrev-ref HEAD)}"
before=$(git rev-parse HEAD)
echo running > ~/deploy.state
log "saving the database"
docker compose exec -T db pg_dump -U fyp fyp | gzip > ~/db-before-update-$(date +%Y%m%d-%H%M).sql.gz || fail "database backup"
ls -1t ~/db-before-update-*.sql.gz | tail -n +4 | xargs -r rm -f            # keep the last three
for s in api web worker scheduler; do docker tag tracec-$s:latest tracec-$s:before-update 2>/dev/null || true; done

log "pulling $branch"
git fetch --quiet origin "$branch" || fail "fetch"
git checkout --quiet -B "$branch" "origin/$branch" || fail "checkout"
after=$(git rev-parse --short HEAD)
log "now at $after ($(git log -1 --format=%s | cut -c1-80))"

rollback() {
  log "rolling back to ${before:0:7}"
  git checkout --quiet "$before"
  for s in api web worker scheduler; do docker tag tracec-$s:before-update tracec-$s:latest 2>/dev/null; done
  docker compose up -d --force-recreate
}

log "building (web and worker stopped to free memory)"
docker compose stop web worker
if ! docker compose build api web worker scheduler; then rollback; fail "build"; fi
log "starting"
if ! docker compose up -d; then rollback; fail "up"; fi
# the API and the frontend answer inside their containers (the public address may be https on a name, so not curled here)
api=""; web=1
for i in $(seq 1 60); do
  api=$(docker compose exec -T api python -c "import urllib.request;print(urllib.request.urlopen('http://localhost:8000/health').status)" 2>/dev/null)
  docker compose exec -T web node -e "fetch('http://localhost:3000/login').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))" 2>/dev/null; web=$?
  [ "$api" = 200 ] && [ "$web" = 0 ] && break
  sleep 3
done
[ "$api" = 200 ] && [ "$web" = 0 ] || { docker compose logs --tail 40 api web; rollback; fail "health"; }
echo done > ~/deploy.state
log "DONE: $branch at $after"
