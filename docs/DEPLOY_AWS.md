# Demo deployment on one EC2 instance

A temporary demo copy on one Ubuntu instance (2 GB of memory is enough, with swap). Not a production setup: plain http, one instance, no backups.

## What runs
`docker-compose.yml` plus `deploy/aws/docker-compose.aws.yml`: database, Redis, object store, API, one worker, scheduler, the frontend (production build) and Caddy.
Only Caddy publishes ports (80, 443). One origin: `/api-proxy/*` goes to the API, `/submissions/*` to the object store (signed upload and download links), everything else to the frontend.

## Set up a fresh instance
1. Security group: allow 22 (your address), 80 and 443.
2. On the instance: `sudo apt-get install -y docker.io docker-compose-v2 python3`, add your user to the `docker` group, log in again.
3. Copy the code (from your machine): `git archive HEAD | ssh -i key.pem ubuntu@<ip> 'mkdir -p ~/tracec && tar -x -C ~/tracec'`
4. `cd ~/tracec && bash deploy/aws/setup.sh http://<ip>` (writes `.env` and `deploy/aws/s3.json` with new storage keys, adds swap), then
   `echo "COMPOSE_FILE=docker-compose.yml:deploy/aws/docker-compose.aws.yml" >> .env`
5. `docker compose build` (about 5 to 10 minutes).
6. Load the demo: copy a bundle (`docs/DEMO_BUNDLE.md`) to the instance, then
   `python3 scripts/demo_bundle.py import ~/demo_bundle-<date>.zip --password "<a new password>" --yes`
   Always give a new password: the default one is written in the repo.
7. **Disable the platform root** (its password and second-factor secret are in `backend/dev.env`):
   `docker compose exec -T db psql -U fyp -d fyp -c "update users set disabled_at = now() where is_platform_root or email = 'admin@demo.invalid'" -c "delete from sessions"`
   (`reset-demo.sh` does this too.)

## Demo logins (T10.8)
Add `DEMO_LOGIN=1` to `.env` on the instance and run `docker compose up -d api`. The sign-in page is then four one-press buttons
(applicant, reviewer, lead reviewer, county admin): no password, and the accounts are **writable and shared** by every visitor. They
cannot change the accounts themselves (password, name, second factor) or the county's members; everything else they can, and
`reset-demo.sh` undoes it. A demo account uploads only the sample files (`cache/demo_samples/`, in the bundle). Remove the line (and
`up -d api` again) to switch it off.

**No model calls.** This override sets `GEMINI_OFFLINE=1` on the API, worker and scheduler, and there is no key on the instance: every
answer comes from `cache/` or is not given. The samples' answers are all there, so they are processed fully. Optional:
`DEMO_PROCESSING_SECONDS=<n>` in `.env` makes a demo application wait about n seconds while processing (the samples take about six minutes
on their own on a small instance, so 0 is fine).

**Check it:** `docker compose run --rm --no-deps -T -v "$PWD/scripts:/code/scripts" -e DEMO_LOGIN=1 api python /code/scripts/demo_check.py`
(a few minutes): it uploads the samples as the county admin, processes them and fails if any model question was not in the cache.

**Reset between demos:** `bash deploy/aws/reset-demo.sh ~/demo_bundle-<date>.zip` re-imports the bundle (a minute or two of downtime),
then turns off the dev admin and the platform root again and ends every session.

## Update after a code change (git: push here, pull there)
`~/tracec` on the instance is a git checkout of this repo, read through a **read-only deploy key** (`~/.ssh/github_deploy`; its public half is under the repo's Settings, Deploy keys). Push the branch from your machine, then on the instance:
`cd ~/tracec && bash deploy/aws/pull-deploy.sh <branch>`. It saves the database, pulls, rebuilds, checks the API and frontend, and goes back to the previous commit if anything fails. `.env`, `deploy/aws/s3.json` and `cache/` are git-ignored, so a pull never touches them. The Deploy workflow runs the same script for `main`.

## Update after a code change (old way, without git)
First save the database: `docker compose exec -T db pg_dump -U fyp fyp | gzip > ~/db-before-update.sql.gz`.
Then repeat step 3, and `docker compose stop web worker && docker compose build web api worker scheduler && docker compose up -d`.
Stopping them first frees memory for the build.

## Limits of this setup
- **https without a domain** (since 3 Dec): `SITE_ADDRESS=tracec-52-63-221-173.sslip.io` (the IP written with dashes; sslip.io answers with that IP), `REDIRECT_FROM="52.63.221.173, 52-63-221-173.sslip.io"` (old addresses that redirect), `COOKIE_SECURE=1` in `.env`, then `bash deploy/aws/set-url.sh https://tracec-52-63-221-173.sslip.io`. Caddy gets and renews a Let's Encrypt certificate by itself. Leave `SITE_ADDRESS` unset for plain http on port 80. With a real domain, put it in `SITE_ADDRESS` instead.
- The address changes if the instance is stopped and started, unless an Elastic IP is attached. After any change of address, on the instance: `bash deploy/aws/set-url.sh http://<new address>` (a few minutes, site down meanwhile).
- No Gemini key and `GEMINI_OFFLINE=1`: only the sample files are processed in full. Demo accounts cannot upload anything else; a password account that uploads another file gets no model answers for it.
- No email is sent by default (`MAILER=log`: mails are files in `cache/mail` on the instance). To send real mail, put `MAILER=smtp`, `SMTP_HOST`, `SMTP_PORT` (587 or 465), `SMTP_USER`, `SMTP_PASSWORD` and `MAIL_FROM` in `.env` and run `docker compose up -d worker scheduler`. Use a sender address your provider has verified.
- The database, storage and Redis keep the development passwords; they are not reachable from outside.
- To remove it all: terminate the instance.

## CI and CD (GitHub Actions)
- `.github/workflows/ci.yml`: on every pull request and push to `main`: frontend (`check:text`, `tsc`, production build) and backend (the stack under docker compose, then `test82`, `test83`, `test84`). No Gemini calls.
- `.github/workflows/deploy.yml`: when CI passes on `main` (or by hand from the Actions tab), packs `main`, uploads it to the instance and runs `deploy/aws/update.sh` there (saves the database, keeps the previous code and images, then `~/deploy.sh`: build, start, health check, automatic rollback). The workflow waits for `~/deploy.state` to say `done` or `failed`.
- Repository secrets (environment `demo`): `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`. The security group must allow port 22 from GitHub's runners (they have no fixed address), or deploy by hand instead.
- Rollback after a failed deploy is automatic. After a good deploy that turns out wrong: `~/tracec-old` and the `before-update` images.
