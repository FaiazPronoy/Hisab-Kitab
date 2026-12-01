# Deployment

One Linux server with Docker, a domain name pointing at it, and ports 80 and 443 open. Nothing here creates an account or a paid service.

## What it needs

Memory limits set in `docker-compose.prod.yml`, next to what the local containers used when idle on 26 November 2026 (`docker stats`, `docs/evidence/memory-idle.txt`). The worker's peak while reading large scans was not measured in this pass; its limit is the one the local setup already runs with.

| Container | Limit | Idle here |
|---|---|---|
| postgres | 512 MB | 100 MB |
| redis | 128 MB | 15 MB |
| api | 768 MB | 149 MB |
| worker | 1.5 GB | not running at the time |
| web | 256 MB | 31 MB |
| caddy | 128 MB | not run here |

The limits add up to about 3.3 GB, so a 4 GB server fits with little room; 8 GB is comfortable. Disk: the images take about 3 GB (api 1.8 GB, Postgres 0.6 GB, web 0.3 GB, Redis and Caddy under 0.1 GB each); every uploaded page adds its file.

## First start

1. Copy the repository to the server and enter it.
2. `cp .env.production.example .env.production`, then fill every empty value. Fill `PAYER_NAME`, `PAYER_IBAN` and `PAYER_BIC`: they go into every payment file, and the API refuses to start with the demo account. Make `API_KEY`, `AUTH_SECRET`, `METRICS_TOKEN`, `POSTGRES_PASSWORD` and `REDIS_PASSWORD` long random strings (`python3 -c "import secrets; print(secrets.token_urlsafe(48))"`). Set `DOMAIN` and `CORS_ORIGINS` to the real domain.
3. `docker compose -f docker-compose.prod.yml --env-file .env.production pull`
4. `docker compose -f docker-compose.prod.yml --env-file .env.production up -d`

Start order is enforced by health checks: Postgres and Redis first; then the API, whose command runs `alembic upgrade head` before it serves, and which is healthy only when `/ready` says the schema is at the newest migration; then the worker and the web app; then Caddy, which gets a certificate for `DOMAIN` on first start.

5. Create the first admin: `docker compose -f docker-compose.prod.yml --env-file .env.production exec api python -m scripts.create_user <username> "<Full Name>" approver <password> --admin`
6. Open `https://DOMAIN`.

Only Caddy publishes ports. Postgres, Redis and the API sit on a private network; the browser reaches the API through the web app's own proxy, which adds the API key on the server.

## Updates

`docker compose -f docker-compose.prod.yml --env-file .env.production pull && docker compose -f docker-compose.prod.yml --env-file .env.production up -d`. Migrations run on the API's start. Take a backup first.

## Backups

`scripts/backup.sh docker-compose.prod.yml .env.production` writes `backups/<time>/db.dump` (pg_dump custom format), `files.tar.gz` (the uploads) and their checksums, and keeps the newest 14. Run it nightly from cron and copy `backups/` off the server.

Restore test: `scripts/restore.sh backups/<time> hisab_restore_check docker-compose.prod.yml .env.production` restores into a new database next to the live one and prints its row counts and schema version. It refuses to restore over the live database unless `FORCE_LIVE=1` is set, which should only be done with the API and worker stopped. The restore was tested on this machine on 26 November 2026; the output is in `docs/evidence/backup-restore.txt`.

## Monitoring

`/ready` for an uptime check. For metrics, add the `prometheus` and `grafana` services from `docker-compose.yml`'s `observability` profile, put `METRICS_TOKEN` in `ops/prometheus/metrics_token`, and keep their ports private. Targets are in `docs/slo.md`.

## Public demo

Set `DEMO_MODE=true`. The samples load at the first start, with a payment run and a bank statement that has one confirmed payment, one exception and one unknown debit. Everything resets every `DEMO_RESET_HOURS`, and no file of any kind can be uploaded unless `DEMO_UPLOADS=true`.

## What was run

On 1 December 2026 the production compose was run on one machine without Caddy: fresh volumes, generated secrets, demo mode on. Migrations ran on start, every container was healthy, the samples loaded, the reset task emptied and reloaded them, and a browser walked through sign-in, review, notes, approval, a payment run, the bank file, a bank exception, search, ledger match, goods receipts, the exports and sign-out. Memory after that: worker 598 MB, api 244 MB, web 102 MB, Postgres 56 MB, Redis 17 MB. A fresh clone with the local compose passed the same walk.

Not run: Caddy with a real domain and certificate, and a clean rented server.
