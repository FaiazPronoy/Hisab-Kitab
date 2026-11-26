# Runbook

What to do for each alert in `ops/prometheus/alerts.yml` and for the failures the app can meet. Commands assume the production compose: `DC="docker compose -f docker-compose.prod.yml --env-file .env.production"`.

## Alerts

| Alert | First look | Fix |
|---|---|---|
| ApiErrorsHigh | `$DC logs --since 15m api`, grouped by `request_id`; `/ready` | A database or Redis outage shows in `/ready`; restart the one that is down. A code error: roll back to the previous `HK_TAG` |
| ApiSlow | the slowest routes in Grafana (latency by route) | Check the database (`docs/schema.md` lists the indexes); a long export or search is expected to be slower |
| QueueBacklog | `hk_queue_depth`, `$DC logs worker` | A large scan holds the worker: add one, `$DC up -d --scale worker=2`. A stuck task is re-sent by the sweeper within 15 minutes |
| DeadJobs | the `failed_tasks` table | Read the error; for a file, reprocess its failed pages from the document page. Nothing is lost: the file and its finished pages stay |
| PaymentExceptions | Bank reconciliation, Needs attention | A person settles each with a reason; the bank file is not changed |
| LlmBudgetNear | `hk_llm_cost_usd`, the `llm_calls` table | Raise `LLM_BUDGET_USD` or wait; at the cap invoices are read offline and sent to review |
| GroundingFailuresRising | invoices with values marked not verified | The model is guessing: check the model name and prompt version in "How this was read"; switch to `LLM_PROVIDER=mock` if needed |

## Failures

- **The model is down or answers badly.** Nothing to do at once: after 5 failures in a row calls stop for 2 minutes (the Inbox says so), invoices are read offline and go to review. If it lasts, set `LLM_PROVIDER=mock`.
- **A document stays in processing.** The sweeper re-sends pages after 15 minutes. If it is still stuck, look at its events on the document page and at `failed_tasks`.
- **Redis restarts.** Queued tasks in Redis may be lost; documents still marked processing are picked up by the sweeper.
- **Postgres is down.** `/ready` fails and the API answers 503; workers retry. Bring Postgres back, then check `/ready`.
- **A payment was confirmed by mistake.** An approver moves it with a reason (confirmed to returned); every move is in the payment history, which cannot be edited. `/payment-events/verify` checks the chain.
- **Restore from a backup.** `scripts/restore.sh backups/<time> hisab_restore_check docker-compose.prod.yml .env.production` restores next to the live database to check it first. To replace the live one: stop api and worker, `FORCE_LIVE=1` with the live database name, start them again.
- **Bad deploy.** Set `HK_TAG` to the previous image, `$DC up -d`. Migrations only add, so an older image runs on a newer schema.
