#!/bin/bash
# One-time setup of a fresh Ubuntu EC2 instance for the demo. Run in the project folder: bash deploy/aws/setup.sh <public url, e.g. http://1.2.3.4>
# Writes .env and deploy/aws/s3.json with new random storage keys (the repo's dev keys are public), an empty file for the Gemini key mount, and 2 GB of swap.
set -euo pipefail
URL="${1:?usage: setup.sh http://<public address>}"
cd "$(dirname "$0")/../.."
if ! swapon --show | grep -q swapfile; then
  sudo fallocate -l 2G /swapfile && sudo chmod 600 /swapfile && sudo mkswap /swapfile >/dev/null && sudo swapon /swapfile
  grep -q swapfile /etc/fstab || echo '/swapfile none swap sw 0 0' | sudo tee -a /etc/fstab >/dev/null
fi
AK="trc$(openssl rand -hex 8)"; SK="$(openssl rand -hex 24)"
printf 'PUBLIC_URL=%s\nS3_ACCESS_KEY=%s\nS3_SECRET_KEY=%s\nCOOKIE_SECURE=0\n' "$URL" "$AK" "$SK" > .env
chmod 600 .env
cat > deploy/aws/s3.json <<JSON
{"identities":[{"name":"app","credentials":[{"accessKey":"$AK","secretKey":"$SK"}],"actions":["Admin","Read","Write","List","Tagging"]}]}
JSON
chmod 600 deploy/aws/s3.json
mkdir -p cache
echo "Done: swap on, .env and deploy/aws/s3.json written."
