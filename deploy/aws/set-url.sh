#!/bin/bash
# Point the deployed copy at a new public address (the IP changed, or a domain or https was added). Run in the project folder on the instance:
#   bash deploy/aws/set-url.sh http://<address>
# Sets PUBLIC_URL in .env, rebuilds the frontend (the upload address is built into it) and recreates the services that read the setting. The site is down for a few minutes.
set -euo pipefail
URL="${1:?usage: set-url.sh http://<public address>}"; URL="${URL%/}"
cd "$(dirname "$0")/../.."
grep -q '^PUBLIC_URL=' .env || { echo "No PUBLIC_URL in .env: run deploy/aws/setup.sh first."; exit 1; }
cp .env .env.before-set-url
sed -i "s#^PUBLIC_URL=.*#PUBLIC_URL=$URL#" .env
docker compose stop web worker      # frees memory for the build
if ! docker compose build web; then
  mv .env.before-set-url .env; docker compose up -d
  echo "Build failed: the old address is back."; exit 1
fi
rm -f .env.before-set-url
docker compose up -d
echo "Now serving $URL"
