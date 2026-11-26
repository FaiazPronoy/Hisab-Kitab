# Service level objectives

Targets for a small team running Hisab Kitab on one server. Each one names the metric it is measured with (`/metrics`, see `ops/prometheus`) and the alert in `ops/prometheus/alerts.yml` that fires before it is broken. They are goals to run against, not measured results: the measured numbers are in `EVALUATION.md` and `docs/evidence/`.

| What | Objective | Measured by | Alert |
|---|---|---|---|
| API answers | 99.5% of minutes in a month `/ready` returns 200 | uptime check on `/ready` | (external check) |
| API errors | under 1% of requests end in a 5xx, over 30 days | `hk_http_requests_total{status="5xx"}` | `ApiErrorsHigh` at 2% for 10 minutes |
| API speed | p95 under 500 ms for every route except uploads and exports | `hk_http_request_duration_seconds` | `ApiSlow` |
| A one-page digital invoice | read and checked within 30 s of upload, 95% of the time | job duration, `hk_job_duration_seconds_avg` | `QueueBacklog` |
| No lost work | every upload ends `done`, `needs_review` or `failed` with a reason; none stays `processing` past the sweep (15 minutes) | `hk_documents{status="processing"}`, `hk_dead_jobs` | `DeadJobs` |
| Money | zero payments confirmed by a wrong bank line | reconciliation benchmark, false auto-confirms | `PaymentExceptions` (a person must look) |
| Grounding | every value from the model is found on its page, or it is not kept as read | `hk_grounding_failures` | `GroundingFailuresRising` |
| Model spend | under the `LLM_BUDGET_USD` cap; calls stop at the cap | `hk_llm_cost_usd` | `LlmBudgetNear` at 80% |

Error budget: at 99.5% availability the API may be unready about 3.6 hours a month. When more than half of it is used, changes wait until the cause is fixed.
