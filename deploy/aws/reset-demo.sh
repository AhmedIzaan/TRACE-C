#!/bin/bash
# Put the demo back as it was (T10.8): the four demo accounts are shared and writable, so visitors' applications, comments and setting
# changes pile up. Run by hand before a demo, in the project folder on the instance:
#   bash deploy/aws/reset-demo.sh ~/demo_bundle-<date>.zip
# Re-imports the saved demo bundle (database, stored files, cache with the sample files), then turns off the accounts whose passwords are
# written in the repo (the dev admin and the platform root) and ends every session. The site is down for a minute or two meanwhile.
# Optional nightly reset (off unless you add it): crontab -e, then
#   0 3 * * * cd ~/tracec && bash deploy/aws/reset-demo.sh ~/demo_bundle.zip >> ~/reset-demo.log 2>&1
set -euo pipefail
BUNDLE="${1:?usage: reset-demo.sh <demo bundle zip>}"
cd "$(dirname "$0")/../.."
# The demo accounts log in with the buttons; their password is never used, so a random one is given.
python3 scripts/demo_bundle.py import "$BUNDLE" --password "$(openssl rand -hex 24)" --yes
docker compose exec -T db psql -U fyp -d fyp -v ON_ERROR_STOP=1 \
  -c "update users set disabled_at = now() where is_platform_root or email = 'admin@demo.invalid'" \
  -c "delete from sessions"
test -f cache/demo_samples/manifest.json || echo "WARNING: no cache/demo_samples/manifest.json: the bundle has no sample files (scripts/make_demo_samples.py)."
test -f cache/demo_samples/replay.json.gz || echo "WARNING: no cache/demo_samples/replay.json.gz: samples take minutes, not seconds (python -m app.demo_replay save)."
echo "Demo reset from $BUNDLE"
