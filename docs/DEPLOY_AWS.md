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
   `docker compose exec -T db psql -U fyp -d fyp -c "update users set disabled_at = now() where is_platform_root" -c "delete from sessions"`

## Demo logins
Add `DEMO_LOGIN=1` to `.env` on the instance and run `docker compose up -d api`. The sign-in pages then offer the demo accounts as
one-press, **view-only** buttons: no password, nothing can be changed or run. Anyone who can reach the site can look at everything
those accounts see, including downloading the sample drawings. Remove the line (and `up -d api` again) to switch it off.

## Update after a code change
First save the database: `docker compose exec -T db pg_dump -U fyp fyp | gzip > ~/db-before-update.sql.gz`.
Then repeat step 3, and `docker compose stop web worker && docker compose build web api worker scheduler && docker compose up -d`.
Stopping them first frees memory for the build.

## Limits of this setup
- **https without a domain** (since 3 Dec): `SITE_ADDRESS=tracec-52-63-221-173.sslip.io` (the IP written with dashes; sslip.io answers with that IP), `REDIRECT_FROM="52.63.221.173, 52-63-221-173.sslip.io"` (old addresses that redirect), `COOKIE_SECURE=1` in `.env`, then `bash deploy/aws/set-url.sh https://tracec-52-63-221-173.sslip.io`. Caddy gets and renews a Let's Encrypt certificate by itself. Leave `SITE_ADDRESS` unset for plain http on port 80. With a real domain, put it in `SITE_ADDRESS` instead.
- The address changes if the instance is stopped and started, unless an Elastic IP is attached. After any change of address, on the instance: `bash deploy/aws/set-url.sh http://<new address>` (a few minutes, site down meanwhile).
- No Gemini key on the instance: new documents that need the model fail at extraction. Adding a key spends credit, and anyone with a demo login could trigger it.
- No email is sent by default (`MAILER=log`: mails are files in `cache/mail` on the instance). To send real mail, put `MAILER=smtp`, `SMTP_HOST`, `SMTP_PORT` (587 or 465), `SMTP_USER`, `SMTP_PASSWORD` and `MAIL_FROM` in `.env` and run `docker compose up -d worker scheduler`. Use a sender address your provider has verified.
- The database, storage and Redis keep the development passwords; they are not reachable from outside.
- To remove it all: terminate the instance.

## CI and CD (GitHub Actions)
- `.github/workflows/ci.yml`: on every pull request and push to `main`: frontend (`check:text`, `tsc`, production build) and backend (the stack under docker compose, then `test82`, `test83`, `test84`). No Gemini calls.
- `.github/workflows/deploy.yml`: when CI passes on `main` (or by hand from the Actions tab), packs `main`, uploads it to the instance and runs `deploy/aws/update.sh` there (saves the database, keeps the previous code and images, then `~/deploy.sh`: build, start, health check, automatic rollback). The workflow waits for `~/deploy.state` to say `done` or `failed`.
- Repository secrets (environment `demo`): `DEPLOY_HOST`, `DEPLOY_USER`, `DEPLOY_SSH_KEY`. The security group must allow port 22 from GitHub's runners (they have no fixed address), or deploy by hand instead.
- Rollback after a failed deploy is automatic. After a good deploy that turns out wrong: `~/tracec-old` and the `before-update` images.
