# API

Base path `/api/v1`. Every route needs the `X-API-Key` header and a signed-in reviewer (`Authorization: Bearer <token>` from `/auth/login`), reading included; only `/auth/login`, `/auth/demo`, `/system` and `/health` need just the key. In the app neither is in the page: the web server adds the key, and the session lives in an `HttpOnly` cookie it turns into the header.

Ids in paths and bodies are UUIDs; anything else gets a 422.

`REQUIRE_LOGIN=false` turns sign-in off for scripts and the evaluation; production refuses to start with it. A clerk gets a 403 when approving an invoice at or above `APPROVAL_LIMIT`. A person with their own approval limit (set on the People page) gets a 403 at or above it. A disabled account gets a 401.

| Method | Path | Purpose |
| --- | --- | --- |
| POST | `/documents` | multipart, field `files` (many) and optional `role` (`auto`, `invoices`, `ledger`, `purchase_orders`) for spreadsheets. 202 with `[{document_id, job_id, status, duplicate_of}]`. A file that fails the type check comes back as `rejected` with `error_code`; a single rejected file returns 422. Over the size limit: 413. |
| GET | `/documents` | `status`, `kind`, `cursor`, `limit` |
| GET | `/documents/{id}` | progress, pages (source, reason, OCR confidence), invoices |
| GET | `/documents/{id}/pages/{n}` | page text and numbered lines with boxes |
| GET | `/documents/{id}/pages/{n}/image` | rendered page for the viewer |
| GET | `/documents/{id}/events` | server-sent events: `{stage, status, page_no, pages_done, page_count}` |
| GET | `/documents/{id}/history` | processing timeline |
| POST | `/documents/{id}/reprocess` | `{scope: failed_only or all}`; `failed_only` re-runs only failed pages; `all` is refused (409) once an invoice in the file is approved or has a payment |
| GET | `/invoices` | filters: `status, supplier, currency, date_from, date_to, min_total, max_total, document_id` |
| GET | `/invoices/{id}` | fields with evidence (quote, line id, box, confidence, source), line items, findings, correction history, and `run_record` (provider, models, prompt versions and hash, schema version, calls, tokens, cost, time; null for a spreadsheet row) |
| PATCH | `/invoices/{id}` | `{corrections: [{field, value, reason}], version}`. Writes audit rows, re-validates and returns the new findings. 409 if `version` is stale. Line items use `line_items[2].amount`. |
| POST | `/invoices/{id}/approve` | optional `{version}`, 409 if it is stale. Marks the document done once none of its invoices wait for review. Returns the next invoice waiting for review. |
| GET | `/review-queue` | needs-review invoices, most severe first |
| GET | `/search` | `q`, `mode=keyword, semantic or hybrid`, plus the invoice filters and `has_findings` |
| POST | `/reconciliations` | `{kind: ledger, ledger_document_id}` or `{kind: duplicate_copy, left_invoice_id, right_invoice_id}` |
| GET | `/reconciliations`, `/reconciliations/{id}` | runs and their items with references to both sources |
| GET | `/invoices/export?format=csv` | CSV with formula injection neutralized |
| GET | `/metrics/summary` | counts, invoices per week, time to approve, the checks that fire most, success and failure rates, p50 and p95 per page source, LLM calls and cost |
| POST | `/maintenance/sweep` | `timeout_seconds` query param (300 to 86400, default 900). Recovers stuck finalizing documents, re-dispatches pending pages, or fails timed-out runs |
| PATCH | `/documents/{id}` | `{role: invoices, ledger or purchase_orders}` for a spreadsheet; re-runs the checks on its rows |
| POST | `/auth/login` | `{username, password}`, returns a session token for the `Authorization: Bearer` header |
| POST | `/auth/password` | `{current, new}`: changes the signed-in person's own password; their other sessions end |
| GET | `/auth/me` | the signed-in reviewer and the approval limit |
| GET | `/compare?left=&right=` | two invoices side by side with their differences; nothing is stored |
| GET | `/payments/ready` | approved invoices not yet in a payment file, earliest due first |
| POST | `/payments/batches` | `{invoice_ids, format: pain001 or csv, execution_date}`, approver only. 409 if an invoice is not approved, already paid or planned in a run; 422 if bank details are missing, the date has passed or a credit note waits for approval |
| GET | `/payments/batches`, `/payments/batches/{id}/file` | payment files and their download |
| GET | `/system` | which extractor reads invoices (offline rules or Gemini), the measured receipt scores, the demo state and whether an inbox folder or mailbox is set up |
| POST | `/demo/load` | loads the demo batch in the background (202); 409 while a load is running, 403 in production, in the public demo or with `DEMO_USERS=false` |
| GET | `/suppliers` | supplier directory: invoices, invoices waiting, unpaid, totals per currency, bank accounts, changed bank details first. `q` filters by name |
| GET | `/suppliers/{key}` | one supplier: bank accounts with first and last seen, approved or changed; usual amounts per currency from approved invoices; learned labels and aliases; invoices |
| POST | `/suppliers/{key}/statement` | multipart `file`: the supplier's statement of account as CSV, XLSX or a digital PDF (422 for a scan). Their debits are matched to our invoices with the ledger rules, their credits to our confirmed payments and credit notes. Returns a reconciliation run with `kind=supplier_statement` and its items |
| GET | `/payables` | unpaid invoices grouped as `overdue`, `this_week` (due within 7 days), `later` and `no_due_date`, plus `awaiting_bank` (sent, not yet confirmed) and `credits`, each with totals per currency; `net` takes the credit notes off; a likely copy is listed with `duplicate_of` and left out of every total. `today` overrides the date |
| GET, POST | `/payment-runs` | list runs; plan one from approved invoices: `{planned_date, invoice_ids, name}` (409 if an invoice is not approved, already paid or in another open run) |
| GET, PATCH, DELETE | `/payment-runs/{id}` | one run with its invoices; change a planned run `{planned_date, name, add, remove}`; drop a planned run |
| POST | `/payment-runs/{id}/file` | approver only. `{format: pain001 or csv}` makes the bank file dated the planned day, with the same checks as `/payments/batches` |
| POST | `/payment-runs/{id}/sent` | approver only, after the file is made. Moves every payment in the file to `sent`; nothing is paid yet. 409 if there is no file or it was sent already |
| GET | `/payment-runs/{id}` | also lists `items`: one payment per invoice with `end_to_end_id`, `status` and its times |
| GET | `/payment-items/{id}`, `/payment-items/{id}/timeline` | one payment, and every state change of it from the event log |
| POST | `/payment-items/{id}/confirm` | approver only, `{reason}` of at least 10 characters. A manual override for proof from the bank; 403 for whoever made the bank file, 409 unless the payment is `sent` or `exception` |
| POST | `/payment-items/{id}/fail`, `/return`, `/cancel` | approver only, `{reason}`. Allowed moves: sent or exception to failed, confirmed to returned, in the file to cancelled; anything else is 409 |
| GET | `/payment-events/verify` | approver only. Walks the hash chain of the payment history and checks that every payment stands where its last event left it: `{ok, checked, broken_at, why}` |
| GET | `/exports/accounting` | `format=csv` or `tally`, `status=approved, paid or all`, `date_from`, `date_to`. See [accounting-export.md](accounting-export.md) |
| GET | `/exports/audit.csv` | the audit trail: changes, notes, approvals and payment events, oldest first. Filters `date_from`, `date_to`, `invoice_id`, `supplier`, `person` (name contains). Cells that start like a formula are quoted |
| POST | `/ask` | `{question, today}`. Picks one fixed query (`owed_to_supplier`, `overdue`, `paid_in_period`, `due_soon`, `top_owed`, `waiting_review`) by rules, or by the model when a provider is set; every slot is checked in code. Returns `path`, `intent`, `slots`, `problems`, `filter` (in words), `rows`, `totals`. A request to act gets `intent: unknown` and no rows |
| GET, POST | `/invoices/{id}/notes` | the note thread on an invoice; `{body}` adds a note, `@username` mentions a colleague. Each note is also an audit row |
| GET | `/notes/mentions` | notes that mention the signed-in reviewer |
| POST | `/invoices/approve-bulk` | `{invoice_ids}`; each is approved under the same rules as one approval. An invoice with an error or critical finding is skipped. Returns `{approved, skipped: [{id, reason}]}` |
| GET, POST | `/users` | admin only. List people; add one `{username, name, role, password, approval_limit, is_admin}` |
| PATCH | `/users/{id}` | admin only. `{name, role, password, approval_limit, clear_limit, is_admin, active}`. An admin cannot disable themself |
| POST | `/inbox/scan` | reads the watched folder and the mailbox now (they are also read every minute by the worker) |
| GET | `/health` | database check |

## Example

```bash
TOKEN=$(curl -s -H "X-API-Key: local-dev-key" -H "Content-Type: application/json" \
  -d '{"username": "nadia", "password": "demo-clerk"}' http://localhost:8000/api/v1/auth/login | python -c "import sys, json; print(json.load(sys.stdin)['token'])")
curl -H "X-API-Key: local-dev-key" -H "Authorization: Bearer $TOKEN" -F "files=@invoice.pdf" -F "files=@ledger.xlsx" http://localhost:8000/api/v1/documents
curl -H "X-API-Key: local-dev-key" -H "Authorization: Bearer $TOKEN" "http://localhost:8000/api/v1/search?q=INV-2041&mode=hybrid"
curl -X PATCH -H "X-API-Key: local-dev-key" -H "Authorization: Bearer $TOKEN" -H "Content-Type: application/json" \
  -d '{"version": 3, "corrections": [{"field": "total", "value": "1250.00", "reason": "misread"}]}' \
  http://localhost:8000/api/v1/invoices/<id>
```

## Bank reconciliation

| Method | Path | What it does |
|---|---|---|
| GET, POST | `/bank-profiles` | saved column mappings: `{name, mapping: {field: header text}, day_first, currency}`. Fields: `booking_date`, `value_date`, `amount`, `debit`, `credit`, `direction`, `currency`, `bank_reference`, `end_to_end_id`, `counterparty_name`, `counterparty_account`, `description`, `balance` |
| POST | `/bank-statements` | multipart `file` (camt.053 XML, CSV or XLSX) and optional `profile`. Adds the lines not seen before and runs reconciliation. 422 with the reason for a file it cannot read, including any XML with a DOCTYPE or ENTITY |
| GET | `/bank-statements`, `/bank-statements/{id}` | statements read, with balance check and new or already known lines; one statement with its lines and decisions |
| | | A confirmation waits for a person (a suggestion) when the uploader also made the bank file, or when the statement's balances do not add up |
| POST | `/reconciliation/run` | runs the rules again over every open line |
| GET | `/reconciliation` | `confirmed`, `needs_attention` (exceptions and suggestions), `unmatched` lines and `stale_payments` (sent, on no statement after `bank_reconcile.stale_after_days`). `today` overrides the date |
| GET | `/reconciliation/export.csv` | every line and its decision; cells that start with `= + - @` are quoted |
| POST | `/bank-lines/{id}/decide` | approver only, `{action: accept, confirm, fail or ignore, item_id, reason}`, reason of 10+ characters. Confirming is refused (403) to whoever made the bank file |

## Reports and three-way match

| Method | Path | What it does |
|---|---|---|
| GET | `/reports/ageing` | `as_of` (default today). Per currency: suppliers with `current`, `1_30`, `31_60`, `61_90`, `over_90` and a total, plus totals. Credit notes count negative; a likely copy is left out |
| GET, POST, DELETE | `/fx-rates`, `/fx-rates/{id}` | rates an admin types in: `{currency, rate_to_bdt, rate_date, source}`. No outside call. The newest rate on or before the day is used; `/payables` gains `bdt` per group and for `net`, and `/reports/ageing` gains `bdt`, each figure with its rate and date and a `missing` list |
| GET | `/reports/ageing.csv` | the same as a CSV, formula-safe |
| POST | `/procurement/upload` | multipart `kind` (`po_lines` or `grns`) and `file` (CSV or XLSX). PO lines uploaded again replace the earlier lines of that PO. Invoices citing those POs are checked again |
| GET, POST | `/goods-receipts` | list receipts; enter one: `{grn_number, po_number, supplier_name, received_on, lines: [{description, quantity}]}`. 409 if that number is already recorded for the PO |
| GET | `/invoices/{id}/three-way` | the invoice lines beside their PO lines, the quantity received and the quantity billed over every invoice on the PO |

## Credit notes and withholding

| Method | Path | What it does |
|---|---|---|
| POST | `/invoices/{credit_id}/credit-target` | `{invoice_id}` sets a credit note against an open invoice of the same supplier and currency; `null` clears it. 409 if that invoice is paid or in a bank file, or if the credit is already spent. A credit note lowers a payment only once it is approved; until then the bank file for that invoice is held (422) |
| GET | `/withholding/rates` | the VDS and TDS categories with their demo rates |
| GET, PUT | `/suppliers/{key}/withholding` | a supplier's `vds_code`, `tds_code` and `has_psr`; only an approver sets them, and every unpaid invoice logs the change |
| GET | `/payment-items/{id}/vds-certificate` | what a Mushak 6.6 certificate states for one payment (a summary, not the official layout) |

`/payables` rows also carry `amount_due` and `credits_applied`; `/payment-runs/{id}` carries `by_supplier` with gross, VDS, TDS and net, and each item its `gross`, `vds` and `tds`.

## Payment terms and approval rules

| Method | Path | What it does |
|---|---|---|
| GET | `/payables` | rows also carry `due_from_terms` and `discount` `{pct, deadline, saves, days_left}` while an early-payment discount is open |
| POST | `/invoices/{id}/approve` | with approval rules, may answer `{status: waiting, step, of, waiting_for}`: your step is recorded and someone else must approve next |
| GET | `/invoices/{id}/approvals` | the rule that applies, its steps and who gave each, and on whose behalf |
| GET, POST, DELETE | `/approval-rules` | admins: `{name, priority, amount_from, amount_below, currency, supplier_norm, step1_role or step1_user_id, step2_role or step2_user_id}`; DELETE switches a rule off and keeps it for the record |
| DELETE | `/delegations/{id}` | ends a hand-over early, by an admin or the person who handed over |
| GET, POST | `/delegations` | `{from_user_id, to_user_id, starts_on, ends_on}`, by an admin or the person going away |
