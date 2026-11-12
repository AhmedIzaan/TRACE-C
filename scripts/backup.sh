#!/bin/bash
# Backup job (docker compose service `backup`). Modes:
#   loop   (default) check every hour; back up when the newest backup is over 24 h old (catches up after sleep)
#   once   back up now
#   restore-check   restore the newest dump into database fyp_restore and compare with the live data
# Layout under /backups (host: ${BACKUP_DIR:-../fyp_local/backups}):
#   snapshots/<YYYYmmdd-HHMMSS>/db.dump, cache/, objects.tsv   one folder per backup
#   objects/            one synced copy of the bucket;  objects_deleted/<date>/  keys removed from the bucket
# Never copies .env (it is not mounted). Keeps the newest 7 snapshots plus the newest one of each of 4 earlier weeks.
set -euo pipefail
B=/backups
DAILY=${KEEP_DAILY:-7}
WEEKLY=${KEEP_WEEKLY:-4}
MAX_AGE=${MAX_AGE_HOURS:-24}

newest() { ls -1 "$B/snapshots" 2>/dev/null | grep -v partial | sort | tail -n 1 || true; }

due() {
  local last; last=$(newest)
  [ -z "$last" ] && return 0
  local t; t=$(date -d "${last:0:4}-${last:4:2}-${last:6:2} ${last:9:2}:${last:11:2}:${last:13:2}" +%s)
  [ $(( $(date +%s) - t )) -ge $(( MAX_AGE * 3600 )) ]
}

backup() {
  local ts dir; ts=$(date +%Y%m%d-%H%M%S); dir="$B/snapshots/$ts"
  mkdir -p "$dir.partial"
  echo "[$ts] backup start"
  pg_dump -Fc -h "$PGHOST" -U "$PGUSER" fyp -f "$dir.partial/db.dump"
  python3 /scripts/backup_s3.py sync "$B/objects" "$B/objects_deleted" "$dir.partial/objects.tsv"
  if [ -d /cache ]; then cp -r /cache "$dir.partial/cache"; fi
  mv "$dir.partial" "$dir"          # a snapshot folder only exists once complete
  prune
  echo "[$ts] backup done: $(du -sh "$dir" | cut -f1) in $dir"
}

prune() {
  local snaps=() keep=() seen=() nweekly=0 s w i
  mapfile -t snaps < <(ls -1 "$B/snapshots" | grep -v partial | sort -r)
  for i in "${!snaps[@]}"; do
    s=${snaps[$i]}
    w=$(date -d "${s:0:4}-${s:4:2}-${s:6:2}" +%G-%V)
    if [ "$i" -lt "$DAILY" ]; then keep+=("$s"); seen+=("$w"); continue; fi
    # older: the newest snapshot of each earlier week, up to WEEKLY weeks
    if [ "$nweekly" -lt "$WEEKLY" ] && [[ ! " ${seen[*]} " == *" $w "* ]]; then seen+=("$w"); keep+=("$s"); nweekly=$((nweekly+1)); fi
  done
  for s in "${snaps[@]}"; do
    [[ " ${keep[*]} " == *" $s "* ]] || { echo "prune $s"; rm -rf "${B:?}/snapshots/$s"; }
  done
  # deleted-object copies older than 7 days
  find "$B/objects_deleted" -mindepth 1 -maxdepth 1 -type d -mtime +7 -exec rm -rf {} + 2>/dev/null || true
}

case "${1:-loop}" in
  once) backup ;;
  restore-check) exec python3 /scripts/restore_check.py "$B" ;;
  loop)
    while true; do
      if due; then backup || echo "backup FAILED"; fi
      sleep 3600
    done ;;
  *) echo "usage: backup.sh [loop|once|restore-check]"; exit 2 ;;
esac
