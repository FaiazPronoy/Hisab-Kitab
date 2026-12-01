# Hisab Kitab (হিসাব কিতাব)

[![CI](https://github.com/FaiazPronoy/Hisab-Kitab/actions/workflows/ci.yml/badge.svg)](https://github.com/FaiazPronoy/Hisab-Kitab/actions/workflows/ci.yml)

**Accounts payable for a small finance team: it reads supplier invoices, receipts, scans and spreadsheets, checks every value against the page, sends doubtful ones to the right reviewer, shows what is due, pays what is approved and exports it to Tally.**
Every extracted value points to the line it came from on the page. If the system cannot find a value in the document, it does not keep it.

| | |
|---|---|
| **Type** | Take-home project, solo (not for a course) |
| **Made by** | Faiaz Abrar Zaman Pronoy |
| **History** | Built in November 2026: the pipeline in five days, then reviewer roles, supplier memory and payments, then Bangladeshi VAT invoices, payment runs, accounting export and the rest of the AP workflow |
| **Docs** | [Architecture](docs/architecture.md), [Database schema](docs/schema.md), [API](docs/api.md), [Accounting export](docs/accounting-export.md), [Design decisions](DECISIONS.md), [Evaluation](EVALUATION.md) |

![Review workstation: the page with every read value boxed, next to the checks that stopped it for new bank details](docs/images/workstation.png)

| | |
|---|---|
| ![Inbox: the next invoice to review, the rest of the queue and the upload box](docs/images/inbox.png) | ![What is due, grouped by due date with totals per currency](docs/images/due.png) |
| ![Bank reconciliation: a bank line beside its payment with the difference marked](docs/images/bank.png) | ![Payment runs from plan to bank file to confirmed by the bank](docs/images/payments.png) |
| ![A supplier file with its bank details history and usual amounts](docs/images/supplier.png) | ![Numbers: where invoices stand, invoices per week, time to approve, checks that fire most](docs/images/numbers.png) |
| ![Accounts payable ageing per currency and supplier](docs/images/ageing.png) | ![Ask the ledger: the rows and the filter that was used](docs/images/ask.png) |

![Sign in: a Mushak 6.3 invoice filed in a manila folder](docs/images/sign-in.png)

---

## Features

**Reading documents**
- PDF (digital and scanned, tested at 1,000 pages), JPG, PNG, multi-frame TIFF, XLSX, XLS and CSV
- Each PDF page is checked on its own: a usable text layer is read directly, anything else goes to OCR
- OCR with RapidOCR, extra clean-up only when a page reads badly, Tesseract as a fallback
- Broken, encrypted, empty, oversized, macro and zip-bomb files fail at once with a clear error code

**Extracting invoices**
- Invoice number, dates, supplier, customer, PO number, currency, subtotal, tax, discount, shipping, total, line items and tax lines
- The model must quote the line each value came from; code checks that the quote and the number are really on the page
- Several invoices in one PDF are split into separate records
- Spreadsheets: ledger-style sheets are mapped once and every row is parsed in code, so a long sheet never goes to the LLM row by row
- A spreadsheet is a list of invoices, a payment ledger or a list of purchase orders, guessed from its headers or chosen on upload; ledger and PO rows are reference data, never reviewed
- IBANs (with their check digits) and labelled account numbers are read from the page, with the line they came from

**Checking the data**
- All money maths in `Decimal`: line totals, subtotal, tax and total, with tolerances in `backend/config/validation.yaml`
- Missing fields, odd dates, unclear currency and low confidence are flagged
- Four kinds of duplicate: same file, same invoice, same number with a different total, and near-duplicates such as `INV-1O8` for `INV-108`
- Invoices are matched against an uploaded ledger, and two copies of an invoice can be compared line by line
- Invoices are matched to uploaded purchase orders: the PO must exist, belong to the same supplier and currency, and not be billed beyond its amount across all its invoices
- Three-way match: purchase order lines and goods received notes, uploaded as a spreadsheet or typed in, are checked against each invoice line: a price above the PO price, more billed than received over every invoice on the PO, and an invoice with no receipt are stopped. The invoice page shows the three side by side
- Each supplier's approved history is a check of its own: changed bank details stop the invoice, and an amount far above the supplier's usual, a new currency or a first invoice are flagged

**Reviewing**
- The page image with the evidence box drawn on it, next to the extracted fields
- Fixing a value re-runs every check at once, withdraws approvals given before, and every change is kept in an audit log
- A review queue sorted by how serious the problems are
- Reviewers sign in, and nothing can be read without signing in. A clerk approves invoices under a limit; larger ones need an approver, and whoever changed the amounts on a large invoice cannot also approve it
- Supplier memory: when a reviewer fixes a field, the label printed before the value is remembered for that supplier and used on its next invoices. A value found this way still has to be on the page
- A suspected duplicate opens side by side with the invoice it resembles
- Light and dark themes, English and Bangla, and layouts for phone, tablet and desktop

**Bangladeshi invoices**
- Taka amounts with `৳`, `Tk` or `BDT`, in lakh and crore grouping such as `1,25,000.00`
- Amounts and dates printed in Bangla digits (`৳১,২৫,০০০.০০`), read and grounded like any other value
- The seller's 13 digit BIN is read from the page with its line; a Mushak 6.3 VAT invoice without one, or with a wrong length, is flagged
- VAT must be at a Bangladesh rate: 15%, or the reduced 10%, 7.5% and 5%
- Credit notes (Mushak 6.7) and debit notes (Mushak 6.8) are recognised by their title or a CN- or DN- number. A credit note that names its original invoice is set against it: once a person has approved it, What is due shows the net and the bank file pays the net; a copy of it never counts. A person can set or clear it
- VAT and tax deducted at source (VDS and TDS) on taka payments: each supplier gets a category, a payment run shows gross, VDS, TDS and net per supplier, the bank file pays the net, Tally posts the withheld amounts to their own ledgers, and a Mushak 6.6 summary is kept per payment. The rates in `config/withholding.yaml` are demo values: check the current NBR order

**Knowing what is due and paying it**
- Payment terms printed on the invoice (Net 30, 2/10 Net 30, payment within 30 days) give the due date when none is printed, kept apart from read values, and What is due shows an open early-payment discount with the money it saves
- What is due: every unpaid invoice as overdue, due in the next seven days, due later or with no due date, with totals per currency
- Credit notes are listed apart and taken off what is owed; an invoice read twice (a PDF and a register row, or a flagged duplicate) is shown once in the totals, with a link to the copy
- Payment runs: approved invoices grouped for one payment date; an approver makes its ISO 20022 `pain.001` or CSV bank file, then marks it sent to the bank
- Paid means the bank confirmed it: each invoice in a bank file is one payment with its own `EndToEndId`, moving from in the file to sent, confirmed, failed, returned or exception. Only a confirmed payment sets the invoice paid; a returned one puts it back in What is due. An approver can confirm by hand with a written reason, but never a payment in a file they made, not even through a statement they upload
- Every payment state change is written to an append-only log the database refuses to edit, chained with SHA-256 so a changed or removed entry is found, also one cut off the end
- Bank statements in ISO 20022 `camt.053` XML, or a bank's CSV or XLSX export read with a column mapping saved per bank: lakh and crore grouping, Bangla digits, Tk, BDT and ৳, debit and credit columns or one signed amount, opening and closing balances checked. A statement uploaded twice, or two that overlap, add each bank line once
- Bank reconciliation by fixed rules, in order: our `EndToEndId`, in its own column or inside the text, with the same amount and currency; the invoice number with the same amount and the beneficiary's account or name and only one candidate; one debit for a whole run; a lookalike is only a suggestion. A bank fee, another currency, another account, two candidates, a second debit, a date before the bank file and a debit with no payment are always exceptions for a person. Money coming back marks the payment returned. No model takes part
- An invoice in a bank file is locked, so it cannot be changed or paid twice
- Accounts payable ageing: current, 1 to 30, 31 to 60, 61 to 90 and over 90 days past due, per supplier and currency, credit notes taken off, with a CSV export
- Taka equivalents in What is due and the ageing, from rates an admin types in (nothing fetched from outside), with the rate and its date beside every converted figure; a currency without a rate is named and left out
- A supplier's statement of account (CSV, XLSX or a digital PDF) checked against our books: invoices we never got, amounts that differ, payments and credit notes on one side only
- The whole audit trail (changes, notes, approvals and payment events) as a CSV, filtered by date, invoice, supplier or person
- Export approved and paid invoices to CSV or to Tally XML vouchers (purchase, payment and debit note), [field mapping here](docs/accounting-export.md)

**Working as a team**
- Notes on each invoice, kept in its audit log; `@name` mentions a colleague, who sees it on their Inbox
- An admin adds reviewers, sets their role and approval limit, and disables people who leave, in the app
- Approval rules on top of the limit: by amount band, currency and supplier, one approver or two in order (never the same person twice); a hand-over lets someone approve for a person who is away, recorded as on their behalf; an invoice waiting more than `APPROVAL_REMINDER_DAYS` gets one reminder note mentioning who has to act
- Several clean invoices can be approved at once; each one still passes the approval limit and four-eyes rule, and one with an error has to be opened
- A watched inbox folder (a subfolder per sender) and, when credentials are set, a mailbox: their files are read like uploads, with the sender recorded
- Supplier files: each supplier's invoices, approved bank details and their history, usual amounts, currencies and the labels supplier memory has learned

**Search and background work**
- Keyword, semantic and combined search with filters
- Ask the ledger: a question in English, Bangla or Banglish ("How much do we owe Bengal Steel?", "Overdue invoices above 1 lakh") picks one of six fixed reports and fills its slots; code checks every slot and runs the query, and the answer is the rows and the filter used. The model never writes SQL; without a key, rules answer the common questions
- Every invoice keeps how it was read (provider, model, prompt hash, schema version, tokens, cost and time), shown under "How this was read"
- Background workers with per-page retries; a failed page does not stop the rest of the file, and only failed pages are re-run
- A separate worker for large scans, so a 1,000-page file does not hold up a one-page receipt

---

## Built with

| Part | Tools |
|---|---|
| API | Python 3.12, FastAPI, Pydantic, SQLAlchemy, Alembic |
| Background work | Celery with Redis |
| Database and search | PostgreSQL 16 with pgvector, pg_trgm and full-text search |
| PDF and OCR | PyMuPDF, RapidOCR (ONNX Runtime), Tesseract, OpenCV, Pillow |
| Spreadsheets | openpyxl, python-calamine, charset-normalizer |
| LLM | Google Gemini (Flash-Lite), or an offline rule-based extractor for runs without a key |
| Embeddings | fastembed with `BAAI/bge-small-en-v1.5`, run locally |
| Web app | Next.js, React, TypeScript, Tailwind CSS, TanStack Query; Schibsted Grotesk, Spline Sans Mono and Noto Serif Bengali |
| Tests | pytest against a real PostgreSQL, ruff |

---

## How it works

```mermaid
flowchart LR
  UI[Next.js] -->|REST + SSE| API[FastAPI]
  API --> PG[(Postgres + pgvector)]
  API --> FS[(File storage)]
  API -->|queue| R[(Redis)]
  R --> I[ingest] --> O[pages: text or OCR] --> X[extract] --> F[validate] --> N[index]
  I & O & X & F & N --> PG
  X --> LLM[Gemini]
```

1. **Upload.** Size and type limits, a magic-byte check against the file extension, and a SHA-256 hash. The same file twice returns the first one.
2. **Ingest.** The file is opened and its pages counted. Problems with the file itself fail straight away and are never retried.
3. **Pages.** Large files are split into page batches. A page that fails three times is marked failed and the rest carry on.
4. **Split.** Multi-invoice PDFs are cut at "Page 1 of N", a new invoice number, a title at the top or a total at the bottom. Only unclear cases go to the LLM.
5. **Extract.** Lines are numbered (`[P3:L14] Total | 1,250.00`). One LLM call per invoice returns every field with its quote and line number. Code then removes any value it cannot find on the page.
6. **Validate.** Rules, duplicate checks and one routing function: `auto_validated` or `needs_review`.
7. **Index.** Full-text and a local embedding for search.

More detail in [docs/architecture.md](docs/architecture.md) and [DECISIONS.md](DECISIONS.md).

---

## Results

Measured with `make eval` on 180 generated invoices (126 in the scored test split), 45 simulated scans, 12 multi-invoice PDFs, a ledger with planted mismatches, six broken files, 30 invoices from six recurring suppliers, 40 real receipts from the public SROIE benchmark and 36 generated Bangladeshi invoices. Full tables in [EVALUATION.md](EVALUATION.md). The rule-parser column is from the run of 24 November 2026; the Gemini column is from the Gemini run of 12 November, on the same dataset, before the Bangladeshi changes.

| Metric | Offline rule parser | Gemini 3.5 Flash-Lite |
|---|---|---|
| Field F1 on digital PDFs (macro) | 0.997 | 0.977 |
| Invoices with every key field right | 0.976 | 0.944 |
| Values given where the document has none | 0 | 0 |
| Wrong or planted invoices sent to review | 16 of 18 | 16 of 21 |
| Line item F1 | 0.922 | 0.967 |
| Multi-invoice PDFs split correctly | 12 of 12 | 12 of 12 |
| Documents processed without a pipeline failure | 1.000 | 0.979 |
| LLM cost for the whole run | $0 | $1.06 |
| Real receipts (SROIE, 40): company, date and total all right | 3 of 40 | 31 of 40 |

Cost is estimated from token counts at paid-tier prices. The run used the free AI Studio tier, so nothing was billed. In the Gemini run 5 of 237 documents failed because the Gemini service answered 503 (busy), and the eval does not retry. Those 5 count as misses in the Gemini column. Every wrong invoice Gemini did read (16 of 16) went to review. In the app, workers retry these errors with backoff.

Other measured results (offline parser unless a line says otherwise):

- Scans: field F1 0.99 on clean, 1.00 on medium and 0.71 on heavy degradation (15 each)
- Planted problems: 16 of 17 caught. The miss is a wrong total on an invoice with no subtotal line
- Ledger reconciliation: every planted mismatch, missing row and ambiguous row found
- Broken files (truncated, renamed, empty, encrypted, fake workbook, wrong type): 6 of 6 handled with the right error
- Supplier memory: six suppliers print their invoice number after a label the parser does not know. After one correction per supplier, the number was right on 24 of their next 24 invoices with memory on and 0 of 24 with it off; the reviewer fixed 6 numbers instead of 28
- Changed bank details: 2 of 2 planted IBAN changes stopped, no false alarm on 22 genuine invoices from the same suppliers
- Real receipts from the public SROIE benchmark (40 scans): Gemini got company 34, date 37 and total 39 right; the rule parser, which looks for printed labels, 15, 14 and 20
- Bangladeshi invoices (26 in the test split: Mushak 6.3 VAT invoices, Tk amounts in lakh grouping, Bangla digits): every key field right on 19 of 19 clean invoices, seller BIN read exactly on 12 of 12; planted problems caught 7 of 7 (wrong VAT rate 2, wrong total 1, a BIN with a digit missing 4), no false alarm on the clean ones. These invoices are generated by `eval/bangladesh.py`, so real ones will be messier

- Bank reconciliation (`make recon-bench`, generated, seed 11, 25 November 2026): 1,000 payments and 941 bank lines of 16 kinds; 801 auto-confirmed, 0 false auto-confirmations, 88 of 88 planted problems sent to a person. The rules and the generator were written by the same person, so this shows the rules do what they were designed for, not how real statements behave. [Details](docs/evidence/reconciliation-benchmark.md)

- Load (`make load`, 1 December 2026, a laptop): with 5,000 invoices the review queue takes 2 database queries instead of 401 and bank reconciliation 7 instead of 805; What is due answers in about 3.3 s with four callers at once, 14.7 s before. [All routes](docs/schema.md#load-run)

Large files, one worker with two processes:

| File | Pages | Time | Pages per minute | Peak worker memory |
|---|---|---|---|---|
| Digital PDF | 1,000 | 147.8 s | 405.9 | 373 MB |
| Scanned PDF | 100 | 838.9 s | 7.2 | 596 MB |

---

## Validation rules

| Rule | Checks | Tolerance |
|---|---|---|
| REQ_MISSING, OPT_MISSING | number, date, supplier, total and currency; customer, subtotal and tax | |
| LINE_MATH | quantity x unit price = amount | max(0.02, 0.05%), error above 1% |
| LINE_QTY_MISSING | a line has a price and an amount that differ but no quantity was read | same as LINE_MATH |
| SUBTOTAL_SUM | line amounts add up to the subtotal | max(0.02, 0.01 per line) |
| TOTAL_MATH | subtotal - discount + shipping + tax = total | max(0.05, 0.01 per line) |
| TAX_LINES, TAX_RATE | tax lines add up, the rate is plausible | 0.02 |
| DATE_SANITY, CURRENCY | future or very old dates, day and month that could be swapped, a bare `$` | |
| LOW_CONFIDENCE | a key field below 0.78, or read from an image | |
| GROUNDING_FAILED | the value was not found in the document and was removed | |
| DUP_INVOICE, DUP_CONFLICT, DUP_SUSPECTED | same invoice; same number with another total; near-duplicate | supplier similarity 0.85, dates within 3 days |
| BANK_CHANGED | the IBAN or account differs from the supplier's approved invoices | |
| AMOUNT_OUTLIER, CURRENCY_CHANGED | over 3 times the supplier's median total; a currency the supplier never used | 3 earlier invoices |
| NEW_SUPPLIER | first invoice from a supplier, shown for information | |
| PO_UNKNOWN, PO_SUPPLIER, PO_CURRENCY | the cited purchase order is missing, for another supplier or in another currency | supplier similarity 85 |
| PO_OVER | all invoices citing a purchase order add up to more than it allows | 0.05 |
| PO_PRICE | an invoice line's unit price is above the price on its purchase order line | 0.01 |
| GRN_SHORT | more of an item is billed, over every invoice on the PO, than goods received notes record | 0 |
| GRN_MISSING | receipts are kept, but none exists for this invoice's purchase order | |
| CREDIT_APPLIED, CREDIT_UNAPPLIED | a credit note was set against the invoice it names; or it names none, or one that is not open | |
| SUSPICIOUS_CONTENT | instructions written inside the document | |

An invoice goes to review on any error, more than one warning, a missing or removed key field, a failed page, a duplicate or suspicious text.

---

## Demo logins

The sign in page has a one-tap button for each person.

| Role | Username | Password |
|---|---|---|
| Clerk | `nadia` | `demo-clerk` |
| Approver and admin | `farhan` | `demo-approver` |

A clerk corrects invoices and approves those under 10,000. Larger invoices and changed bank details need the approver, who is also the admin and can add more reviewers on the People page. The two demo people are created on first start when nobody exists yet.

---

## Run it

You need **Docker Desktop** (with WSL 2 on Windows). The `api` and `web` images are prebuilt on GitHub Container Registry, so the first start downloads them instead of building.

- **Windows:** double-click `RUN-HisabKitab.bat`. It starts Docker if needed, writes `.env`, pulls and starts the containers, loads the demo data and opens the app.
- **By hand:**

```bash
cp .env.example .env
docker compose up -d
make seed
```

The default setup is the light one: Postgres, Redis, the API, one worker that reads every queue, and the web app. `docker compose --profile full up -d` adds a second worker for large scans; set `WORKER_CONCURRENCY=2` with it when Docker has 4 GB or more. If the images cannot be pulled, Compose builds them from source, which takes about 10 minutes.

Open <http://localhost:3000>. API docs are at <http://localhost:8000/docs> (key `local-dev-key` in the `X-API-Key` header, plus a session token from `/auth/login`). Stop everything with `docker compose down`.

On first open the app shows a short welcome with one button, **Load the demo batch**, which reads the same files as `make seed`. It also says which extractor is reading the invoices.

### Use Gemini for real documents

Without a key the app reads invoices with the offline rule parser. It is exact on the generated test invoices but it looks for printed labels, so on 40 real shop receipts it got company, date and total all right on 3 of 40. Gemini got 31 of 40. To switch:

1. Get a free API key at <https://aistudio.google.com/apikey>.
2. In `.env`, set `LLM_PROVIDER=gemini` and `GEMINI_API_KEY=<your key>`, then run `docker compose up -d` again.

On Windows without `make`, run the command after the colon in the Makefile, for example `docker compose exec api python -m scripts.seed_demo`. More reviewers are added on the People page, or with `docker compose exec api python -m scripts.create_user <username> "<name>" clerk|approver <password>`.

| Command | What it does |
|---|---|
| `make seed` | creates the demo reviewers and loads a demo batch: clean PDF, rotated scan, broken PDF, three invoices in one PDF, a wrong total, a ledger, purchase orders, a CSV and an invoice with new bank details; then a payment run and a bank statement with one confirmed payment, one exception and one unknown debit |
| `make test` | unit and integration tests |
| `make eval` | builds the dataset, runs it through the API and writes EVALUATION.md |
| `make bigpdf` | builds a 1,000-page digital PDF and a 100-page scan |
| `make recon-bench` | the bank reconciliation benchmark: 1,000 payments with planted problems, results in `docs/evidence/` |
| `make load` | 5,000 invoices in a separate database: times and query counts of the busiest routes |
| `make lint` | ruff |

---

## Settings

Copy `.env.example` to `.env`. The `.env` file is never committed.

| Setting | What it is |
|---|---|
| `LLM_PROVIDER` | `mock` (default, no key needed) or `gemini` |
| `GEMINI_API_KEY` | needed only for `gemini`; a free key from Google AI Studio works |
| `LLM_MODEL`, `LLM_VISION_MODEL` | Gemini models for text and for the image fallback |
| `LLM_BUDGET_USD` | stops LLM calls once this much has been spent |
| `API_KEY` | key clients send in `X-API-Key`. The web app's server adds it to the browser's calls, so it is never in the page |
| `LOGIN_RATE_LIMIT`, `UPLOAD_RATE_LIMIT` | sign-in tries and uploads allowed per visitor (default `10/minute` and `30/minute`) |
| `METRICS_TOKEN` | when set, `/metrics` needs `Authorization: Bearer <token>` |
| `MAX_UPLOAD_MB`, `MAX_PAGES`, `MAX_SHEET_ROWS` | upload limits |
| `AUTH_SECRET` | signs reviewer sessions; set a long random value outside local use |
| `REQUIRE_LOGIN` | `true` by default: everything needs a signed-in reviewer. `false` is for scripts and the evaluation |
| `TOKEN_HOURS` | how long a session lasts (default 12) |
| `TZ` | the office's time zone, for due dates and "today" (default `Asia/Dhaka`) |
| `APPROVAL_REMINDER_DAYS` | an invoice waiting longer than this gets a reminder note (default 3) |
| `APPROVAL_LIMIT` | invoices at or above this total need an approver (default 10000) |
| `SUPPLIER_MEMORY` | learn labels from corrections (default `true`) |
| `TALLY_VDS_LEDGER`, `TALLY_TDS_LEDGER` | the ledgers withheld VAT and tax are posted to |
| `PAYER_NAME`, `PAYER_IBAN`, `PAYER_BIC` | the paying company written into `pain.001` files |
| `TALLY_COMPANY`, `TALLY_CURRENCY`, `TALLY_PURCHASE_LEDGER`, `TALLY_VAT_LEDGER`, `TALLY_BANK_LEDGER` | the Tally company, its currency and the ledgers vouchers post to |
| `INBOX_DIR` | watched folder; files dropped in (a subfolder per sender) are read every minute. `/data/inbox` in Docker (the `./inbox` folder); left empty, nothing is scanned |
| `IMAP_HOST`, `IMAP_USER`, `IMAP_PASSWORD`, `IMAP_FOLDER` | a mailbox whose unread attachments are read; off unless the first three are set |
| `DEMO_USERS` | create the demo clerk and approver when nobody exists yet (default `true`) |
| `DEMO_MODE` | the public demo: one-click clerk and approver with no password shown, uploads and admin changes off, a notice on every page, the inbox off, and a daily reset of all data (default `false`) |
| `DEMO_UPLOADS`, `DEMO_RESET_HOURS` | allow uploads on the demo anyway; hours between resets (default 24) |
| `APP_ENV` | `production` refuses to start with the local API key, session secret, database password, demo users, the demo payer account, no metrics token or sign-in off |

Health and monitoring: `/health` answers when the process is up, `/ready` when the database is at the newest migration and Redis answers, and `/metrics` serves Prometheus metrics (requests and latency by route, queue depth, payment states, review rate, model calls, tokens, cost and cache hits, grounding failures). `docker compose --profile observability up -d` adds Prometheus and Grafana with a dashboard and alert rules from `ops/`; targets are in [docs/slo.md](docs/slo.md).

---

## Tests

- `make test` runs **397 tests** against a real PostgreSQL, with Celery tasks run inline
- They cover file checks, OCR fallbacks, spreadsheet parsing, extraction and grounding, every validation rule at its tolerance, duplicates, reconciliation, the API, corrections and audit, reprocessing failed pages, recovery of stuck jobs and broken LLM answers
- And the review side: sign-in and roles, the approval limit and four-eyes rule, supplier memory, changed bank details, ledger and invoice-list sheets, purchase order matching, and payment files checked against the pain.001 structure
- And the product around it: Bangladeshi amounts, Bangla digits, BIN and Mushak 6.3 checks, supplier files, what is due, payment runs from plan to bank confirmation, the payment state machine and its hash-chained log, two requests at once, migration up and down with old data, Tally and CSV export that balances, notes with mentions, people and personal limits, the inbox folder and mailbox, and bulk approval under the same rules
- GitHub Actions runs the tests, ruff and the web build on every push, then a small eval gate: 20 generated invoices read by the offline parser, failing the build if field F1 or the grounding rule drops below `eval/gate_floor.json`. Then it publishes the `api` and `web` images

---

## Project structure

```
backend/
  app/api/           routes, auth, response shapes
  app/pipeline/      ingest, pdf, ocr, sheets, layout, segment, extract, validate, reconcile, index,
                     memory (supplier labels), payments (pain.001 and CSV), accounting (CSV and Tally),
                     inbox (watched folder and mailbox)
  app/workers/       Celery app and tasks
  app/db/            models and migrations
  config/            validation.yaml
  tests/             unit and integration tests
eval/                dataset generators (including Bangladeshi invoices), scan simulator, runner, scorer, report
web/                 Next.js app
docs/                architecture, schema, API, screenshots
scripts/             demo seed, reviewer accounts, large-file benchmark
```

---

## Notes

- The main test set is generated, so real supplier invoices will be messier.
- Values read from a page image by the vision fallback have no box to highlight.
- Invoices longer than 10 pages take their header fields from the first and last two pages.
- The three-way match pairs lines by their descriptions; an item named very differently on the invoice and the purchase order is not paired and is not checked.
- PyMuPDF is AGPL-3.0. A closed deployment would need its commercial licence or a switch to `pypdfium2`, which `pipeline/pdf.py` keeps in one place.

---

## Licence

Copyright 2026 Faiaz Abrar Zaman Pronoy. All rights reserved.
You may read the code and run it to evaluate it. You may not copy it, hand it in
as your own work, or publish it. See [LICENSE](LICENSE).
