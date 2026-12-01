# Design decisions

Short records of the choices that shape the system: the context, what was chosen, what else was considered and why.

## 1. Python for API and pipeline (FastAPI, not NestJS)

OCR, PDF parsing, pandas and the LLM SDKs are Python libraries. A Node API would still need a Python worker for all of them, so the system would carry two languages, two sets of models and a network hop between them. FastAPI with Pydantic v2 lets one set of models describe the API, the LLM response schema and the stored records.

## 2. Celery and Redis with an atomic page counter

OCR is CPU-bound, so prefork processes fit better than an async event loop. Celery gives `acks_late`, soft time limits, per-queue routing and retry with backoff out of the box. A large PDF fans out into page ranges; each finished page runs `UPDATE documents SET pages_done = pages_done + 1 ... RETURNING`, and the task that sees `done + failed == page_count` starts finalize. A Celery chord was rejected: chords keep state in the result backend, fail as a unit and are hard to resume after one bad page.

Scans over 60 pages go to a separate `ocr_heavy` queue so a one-page receipt never waits behind them.

## 3. One database: PostgreSQL 16 with pgvector, pg_trgm and tsvector

Relational integrity, the audit trail, full-text search, fuzzy matching on invoice numbers and vector search all live in one store, so hybrid search is a single SQL query with shared filters. A separate vector database would add a second source of truth to keep in sync for a few thousand 384-dimension vectors.

## 4. Page-level text-layer vs OCR decision

Every PDF page is classified on its own: at least 40 alphanumeric characters, at least 85% normal characters (broken CID fonts produce symbol floods and replacement characters) and no single image covering more than 85% of the page. A PDF that mixes typed and scanned pages is common; deciding per file would OCR good text or miss scanned pages.

## 5. RapidOCR first, Tesseract as fallback

RapidOCR runs PP-OCR models on ONNX Runtime: no torch or PaddlePaddle, a small image, CPU speed, and line boxes with confidences. Tesseract is the fallback when RapidOCR fails or reads with low confidence after preprocessing. Both sit behind one `OcrEngine` interface. The measured comparison on the degraded set is in EVALUATION.md.

Preprocessing runs only when a raw pass scores below 0.68 mean confidence, and each step (upscale, deskew, CLAHE, denoise) only runs when the image needs it. Blanket binarization was rejected because it destroys light print and coloured stamps.

## 6. Line-numbered layout text for the LLM

Words are grouped into lines by vertical position, wide gaps become ` | ` and each line gets an id such as `[P3:L14]`. The model has to cite the line id and a verbatim quote for every value. That makes three things possible: code can check the value, the UI can draw a box around the evidence, and the prompt stays small.

## 7. No invented values, enforced in code

The prompt asks the model to copy, never compute. That is not trusted. After every call, each value is kept only if its quote is found in the page text (exact or fuzzy at 0.9 or more to tolerate OCR noise) and the value itself can be read from the quote (its digits for amounts and dates, fuzzy text match for names). Otherwise the value becomes null with reason `unverified` and the rule `GROUNDING_FAILED` sends the invoice to review. Final confidence is the minimum of model confidence, OCR confidence of the evidence line and the quote match score.

## 8. Money in Decimal, maths in Python

Amounts are parsed into `Decimal` and stored as `NUMERIC(18,4)`. All arithmetic checks (line maths, subtotal, total, tax) run in Python with configurable tolerances in `config/validation.yaml`. The LLM never does arithmetic and never validates.

Number format is voted over every amount on the document (`1.234,56` versus `1,234.56`). Ambiguous dates such as `03/04/2026` are decided by other unambiguous dates on the same document, then by currency (USD month-first; GBP, EUR, BDT, INR and similar day-first). If still unsure, a best value is kept with an `ambiguous_date` warning.

## 9. Tolerances

| Check | Tolerance | Why |
| --- | --- | --- |
| Line maths | max(0.02, 0.05%) | unit prices are often rounded to 2 places on the document |
| Subtotal | max(0.02, 0.01 per line) | each line can carry one cent of rounding |
| Total | max(0.05, 0.01 per line and tax line) | tax rounded per line versus on the total |
| Tax lines | 0.02 | |
| Ledger amount | 0.02 | a payment should match its invoice to the cent |

The first version used 0.5% of the total. The evaluation showed why that is wrong: a planted error of 100.00 on a 42,159.91 invoice is 0.24%, inside the tolerance, and none of the four planted wrong totals in the test split was caught. Rounding adds cents per line, not a percentage of the amount, so the tolerances are now counted in cents per line.

A total that only reconciles when prices already include tax is an `info` finding, not an error.

## 10. Review routing

One function decides: any critical or error finding, more than one warning, any key field missing or unverified, any failed page, any duplicate or suspicious content sends the invoice to review. Everything else is `auto_validated`. A correction re-runs every rule immediately.

## 11. Spreadsheets: map columns once, parse rows in code

A register sheet (one invoice per row) is never sent to the LLM row by row. Column headers are mapped with a synonym list; only if that fails is the LLM shown the headers and five sample rows once. All rows are then parsed deterministically, so a 100,000-row ledger costs at most one call. Form-style sheets (one invoice laid out in cells) are serialized as `[S1:R4C2] value` lines and go through normal extraction.

## 12. Gemini 3.5 Flash-Lite, temperature 0, with a provider interface

The cheapest current model with JSON-schema structured output: $0.30 per million input tokens and $2.50 per million output tokens (Gemini pricing page, checked 2026-11-06). Gemini 3.5 Flash ($1.50 in, $9.00 out) is the vision fallback. Provider and model are environment variables. A `MockProvider` runs a label-based parser so the whole system and its tests work offline; it doubles as the rule-based baseline in the evaluation. Answers are capped at `LLM_MAX_OUTPUT_TOKENS` (16,384): the first cap of 4,096 cut off the JSON for invoices of about 30 lines, which the evaluation caught.

Every call is cached by hash of prompt version, model and input, so reruns and repeated evals cost nothing. A token bucket, a concurrency semaphore and a spending cap (`LLM_BUDGET_USD`) bound cost.

## 13. Invoice boundaries in multi-invoice PDFs

Each page boundary is scored from cheap signals: "Page k of N", a changed invoice number, a title in the top quarter, a total near the bottom of the previous page, repeated column headers. Only boundaries the signals leave undecided (score between 0.35 and 0.65) go to the LLM with the first 400 characters of both pages. Blank pages separate invoices.

## 14. Duplicates in four tiers

Same file hash (the upload returns the existing document), same supplier and number and total (`DUP_INVOICE`), same supplier and number with a different total (`DUP_CONFLICT`, possible tampering) and near-duplicates: similar supplier, same total, dates within 3 days, number different or an OCR variant such as `INV-1O8` for `INV-108` (`DUP_SUSPECTED`).

## 15. Reconciliation never guesses

Ledger rows match invoices by normalized invoice number first, then by fuzzy supplier plus amount plus date window. More than one candidate is reported as `ambiguous` instead of picking one. Line items in a copy comparison are paired with the Hungarian algorithm on description similarity and amount.

## 16. Hybrid search with reciprocal rank fusion

Keyword search uses `websearch_to_tsquery` with weighted fields plus trigram similarity for exact ids such as `INV-88392`; semantic search embeds a short invoice card with local `BAAI/bge-small-en-v1.5` (no API, CPU). Both lists are fused with RRF (k = 60). Keyword plus filters is the main tool; semantic search helps with descriptive queries.

## 17. UI components written by hand

The brief suggested shadcn/ui. The screens need a button, a card, a status chip and a confidence pill, so these are four small components in `web/components/ui.tsx` in the same style, without the generator and its Radix dependencies.

## 18. Security choices

API key on every route (constant-time compare), CORS locked to the web origin, upload rate limit, size, file-count, page, frame, row and pixel caps, magic-byte checks, UUID storage keys, macro workbook and zip-bomb rejection, encrypted PDFs rejected with a clear reason, CSV export that neutralizes formula injection, non-root containers and structured logs that carry ids and counts only, never document text or field values. Text inside documents is wrapped in `<untrusted_document>` tags; instruction-like text raises `SUSPICIOUS_CONTENT`. The residual risk: a fake total that is really printed passes grounding; arithmetic checks and reconciliation are what catch it.

## 19. Supplier memory learns labels, never values

When a reviewer fixes a field, the fixed value is looked up on the page and the words printed before it ("Our ref", "Factuur nr") are stored for that supplier. On the next invoice from the supplier, an empty field is searched for under that label, and whatever is found goes through the same grounding check as a model answer. So memory can only point at text that is on the page; it cannot invent a number, and one wrong correction cannot spread a wrong value. A corrected supplier name is stored as an alias, so a misspelt header is filed under the right supplier for duplicate and history checks. EVALUATION.md measures it with memory off and on over the same invoices.

## 20. Reviewers, an approval limit and four eyes

Sessions are an HMAC-signed token from the standard library and passwords use scrypt, so no extra package is needed. The API key still guards every route; the session only says who is acting. Two roles: a clerk corrects and approves under `APPROVAL_LIMIT`, an approver can also approve above it and create payment files. Whoever changed the amounts, supplier or bank details of a large invoice cannot approve it as well. The limit is compared with the total in the invoice's own currency; one limit per currency would be the next step.

## 21. Supplier history as a fraud check

Changed bank details on a supplier invoice are the usual way invoice fraud works, so the IBAN or account on each invoice is compared with the supplier's earlier invoices. Only approved or auto-validated invoices count as history, so a fraudulent invoice cannot vouch for the next one. A change is an error and stops the invoice; the message asks for a phone check with the supplier, which is what an AP team should do anyway.

## 22. Payment files

Approved invoices are paid through an ISO 20022 `pain.001.001.09` file, the format European and many other banks accept for bulk credit transfers, or a CSV for banks without it. The rows are locked while the file is built, and an invoice in a file cannot be edited or added to a second file. The file is kept in the database so it can be downloaded again.

## 23. Spreadsheets have a role

A payment ledger and a list of invoices look alike but mean different things: ledger rows are payment records to reconcile against, invoice-list rows are invoices to check. The role is guessed from sheet names and headers ("Payments", "Paid", "Remittance") and can be set on upload or changed later. Ledger rows are never reviewed, approved or counted as duplicates. A third role, purchase orders, is guessed from a PO column with no invoice column.

## 24. Two-way purchase order matching

An invoice that cites a PO is checked against the uploaded purchase orders: the PO must exist, be for the same supplier and currency, and the invoices citing it must not add up to more than its amount. When no purchase orders have been uploaded at all, nothing is flagged, so the check never punishes a team that does not use POs. Purchase orders that arrive after their invoices trigger a re-check of those invoices. Goods receipts are left out: matching received quantities would need a receiving process this project does not have, so the README calls this two-way matching, not three-way.

## 25. Prebuilt images and a light setup by default

The first run used to build both images on the visitor's laptop, about ten minutes and 4 GB of memory. CI now pushes the `api` and `web` images to GitHub Container Registry; Compose lists both `image:` and `build:`, so it pulls and only builds when the pull fails. The default setup runs one worker that reads every queue and also runs the scheduler (`celery worker -B`); the separate large-scan worker is `--profile full`. A slow scan can hold up a small receipt in the light setup, which is the price of fitting a demo into a small machine.

## 26. Bangladeshi invoices through the same grounding

Bangla digits are translated to 0 to 9 at the start of every parser, so a value is still checked against the characters printed on the page. The lakh grouping (12,50,000) is a known number shape, so the number-style vote never mistakes it for European decimals. The BIN is found by pattern after its label, like a bank account, so it always comes with its line; the buyer's BIN is skipped because Mushak 6.3 prints both. The VAT check allows 15%, 10%, 7.5% and 5% within 0.2 points and only runs on taka or Mushak invoices, so no other invoice gains a warning.

## 27. Payment runs reuse the bank file code

A run is planned, gets its bank file, then is marked paid. The file is made by the same function as the one-off `/payments/batches`, so the locking, the IBAN checks and the pain.001 layout did not change. "Paid" is a timestamp, not a new status, because the supplier history and duplicate checks count approved invoices, and a paid invoice must keep counting.

## 28. Tally vouchers balance by construction

The purchase line is the total less VAT, not the printed subtotal, so every voucher balances even when discount or shipping lines are present. Only invoices in the books' currency are exported, because a foreign-currency voucher needs a rate the invoice does not carry; the response says how many were left out.

## 29. People and limits in the database

Roles, an admin flag, an active flag and a personal approval limit live on `users`. The session token still only carries the user id, and every request reloads the user, so disabling someone takes effect at once. The four-eyes rule and the role limit are unchanged; a personal limit can only make someone stricter or looser than the role default, and an admin cannot disable themself.

## 30. Bulk approval cannot skip a rule

Bulk approval calls the same `approve_one` function as a single approval, invoice by invoice, and refuses any invoice with an error or critical finding. That keeps the fast path for clean invoices without a second set of rules to keep in step.

## 31. Inbox import as an upload

Files from the watched folder or a mailbox go through the same storage, type checks and hash de-duplication as an upload; only the source and sender are recorded. A file younger than five seconds is left for the next scan, so a half-copied PDF is never read.

## 32. Paid means the bank confirmed it

Context: a payment run went from bank file to paid with one button, and every invoice in the file used its invoice number as the bank reference. Two suppliers can share an invoice number, so a bank statement could never be matched back with certainty, and "paid" only meant that someone clicked.

Decision: one payment item per invoice in a bank file, with its own `EndToEndId` (`HK` and the item's id in hex, 34 characters of letters and digits, inside the 1 to 35 characters and the Latin character set that the EPC SEPA credit transfer guidelines allow). The item moves through a small state machine in one module (`pipeline/payment_state.py`); every move locks the row and writes an event in the same transaction. `paid_at` is set only on confirmation. The event log is append-only in the database and chained with SHA-256.

Rejected: keeping `paid` as a run status (it describes a click, not the bank); a separate audit service (one table and a trigger do it in the same transaction); a Merkle tree (a linear chain is enough to find the first changed row, and simpler to explain).

Trade-off: until bank statements are reconciled (next step), an approver who did not make the file confirms by hand, with a reason that is kept. The chain proves that history was not edited after the fact; it does not stop someone with database owner rights from disabling the trigger and rewriting the whole chain, which needs the hash to be kept outside the database as well.

## 33. Bank reconciliation by rules a person can read

Context: a payment must count as paid only when the bank says so, and a wrong confirmation pays nobody but hides a debt.

Decision: statements are read from camt.053 (paths as in the banks' camt.053.001.08 guides) or a bank export with a saved column mapping, into one line format with money in `Decimal` and a debit negative. Matching is four fixed tiers in `pipeline/reconcile/bank.py`; only the first two and an unambiguous whole-run debit confirm. Every case the brief lists as risky is an exception for a person. A returned payment is found by its own reference on a money-in line rather than by the `RvslInd` flag, which the bank guide used here does not describe.

XML safety: the standard library parser never fetches external entities, and the code refuses any statement that declares a DOCTYPE or ENTITY before parsing it, so entity expansion attacks cannot start. This avoided adding `defusedxml` as a dependency.

Rejected: letting the model match (it can be talked into a match, and a confirmation decides money); optimal assignment over all lines (a global optimum can still pair the wrong two when two payments are alike; an exception is safer than a guess).

Trade-off: the benchmark is generated by the same person who wrote the rules, so it proves the rules, not real-world recall. Lines from real bank exports will need more saved mappings.

## 34. Three-way match pairs lines with the Hungarian algorithm

Context: two-way PO matching compared totals only. A real AP check compares each billed item with what was ordered and what arrived.

Decision: PO lines and goods received notes are their own tables, filled from a spreadsheet or typed in. Invoice lines are paired one to one with PO lines by description similarity using `scipy.optimize.linear_sum_assignment`, the same method the copy comparison uses, so two similar invoice lines cannot both claim one ordered item. Received and billed quantities are added up over every invoice that cites the PO, because a supplier can bill one order in parts. Nothing is checked until the team has uploaded some PO lines or receipts, as with two-way matching.

Rejected: a greedy best match per line (it can give the same PO line to two invoice lines, and then one of them is checked against the wrong price); asking the model to pair lines (pairing is arithmetic on known data).

Trade-off: an item described very differently on the invoice and the PO falls below the similarity threshold and is not checked. GRN quantities come from spreadsheets or a person, not from a scanned delivery note, so they carry the file and row instead of a quote on a page.

## 35. Credit notes are set against one invoice, not spread over a supplier

Context: a credit note lowers what is owed, but counting it once in a supplier total and again in a payment is how money goes missing.

Decision: a credit note that names its original invoice (Mushak 6.7 must; ICAB tax compliance manual, VAT part, page 45) is set against that invoice when exactly one open invoice from the same supplier and currency carries the number. The invoice's amount due is its total less the credit; What is due, the bank file and the ageing all use it. When the invoice is paid the credit is used up. Otherwise a person picks the invoice.

Trade-off: a credit note that names no invoice waits for a person instead of being spread automatically over the oldest invoices, which some AP tools do.

## 36. VDS and TDS as demo rates in a file

Context: payments to Bangladeshi suppliers withhold VAT (VDS) and income tax (TDS), and the rates change with each finance act and NBR order.

Decision: the rates live in `config/withholding.yaml`, headed as demo values, with their sources: VDS from SRO No. 240-AIN/2021/163-Mushak (29 June 2021) as tabled in the ICAB manual, pages 37 and 38; TDS from PwC Worldwide Tax Summaries, Bangladesh, last reviewed 31 July 2026. Each supplier gets one VDS and one TDS category. Both are worked out on the invoice amount less VAT, rounded half up to the paisa, and TDS rises by half without proof of return submission. The bank file pays the net; Tally posts the withheld amounts to their own ledgers.

Not done: the 2025 VAT deduction at source rules and their 2026 amendment were not read, the TDS table is a secondary summary rather than the Act and its SROs, and the Mushak 6.6 output is a summary of what the certificate states, not the official form. A tax adviser should check all three before real use.

## 37. A due date worked out from terms is not a read value

Terms such as 2/10 Net 30 are read from the page with their line, like a BIN. The due date they give is stored in its own column, never in `due_date`, because the grounding rule says a value not on the page is never kept as read. What is due and the ageing use the printed due date when there is one and the worked-out one otherwise, and say which.

## 38. Approval rules sit on top of the fixed rules

The approval limit, new bank details and four eyes are checked first and cannot be switched off by a rule. A rule only adds who must approve: one approver or two in order, by amount band, currency and supplier. With no rule the app behaves as before. A delegate's approval is stored as given on behalf of the person away, so the log says both names. Category rules (by expense type) are not built, because invoices carry no category yet.

## 39. A supplier's statement goes through the same matching as the ledger

Context: suppliers send a statement of account; an accountant checks it line by line against the books.

Decision: the statement is read by the bank statement parser (a sheet, or the words of a digital PDF put into columns by their position), and its debits are matched to our invoices with the same `match_ledger` rules as the payment ledger. Credits are matched to confirmed payments by `EndToEndId` or invoice number, then by one exact amount, and to credit notes by number. What is left on either side is listed.

Rejected: OCR of scanned statements (a wrong digit in a statement is worse than asking for the sheet); asking the model to pair lines.

## 40. The audit trail is one CSV from four logs

Changes, notes, approval steps and payment events are kept in their own tables. The export reads all four, sorts by time and filters by date, invoice, supplier and person. Every text cell goes through the same formula guard as the accounting export, so a note that starts with `=` cannot run in a spreadsheet.

## 41. Exchange rates are typed in, never fetched

Context: What is due and the ageing are per currency; a manager wants one figure in taka.

Decision: an admin types a rate and its date; the newest rate on or before the day is used, rounded half up to the paisa, and every converted figure is printed with its rate and date. A currency without a rate is named and left out of the taka total.

Rejected: a live rates API (an outside call, and a rate that changes under a report already printed).

## 42. A run record on every invoice

Each extraction records the provider, model, prompt versions, a hash of every prompt text, a hash of the answer schema, the calls made (and how many came from cache), tokens, cost and time, on the invoice itself. A changed prompt or schema changes its hash, so two results can be compared knowing whether they were read the same way. The record is in the invoice detail, not in lists, to keep lists light.

## 43. Ask the ledger picks a report, it never writes a query

Context: managers ask questions in English, Bangla and Banglish; letting a model write SQL would let a question (or text pasted into it) read or change anything.

Decision: six parameterised queries. Rules (keywords, lakh and crore, Bangla digits and months, fuzzy supplier names) or, when a provider is set, the model choose one and fill its slots as structured output. The same `check()` then validates every slot: the supplier must be on file, amounts positive numbers, months 1 to 12, days 1 to 365. A request to approve, pay, change or delete gets no rows. The answer shows the filter in words, so the reader can see what was asked of the books.

Trade-off: a question outside the six reports gets examples instead of an answer.

## 44. No secret in the browser

The web app's own server proxies `/api/v1/*` to the API and adds the API key from its environment. The browser bundle has no key, page images and the progress stream go through the same proxy, and the API trusts the visitor address the proxy passes only on requests that carry the key. Sign-in tokens still decide who may do what.

## 45. Metrics without a client library

Prometheus text is small enough to write by hand: request counts and latency histograms by route template are kept in the API process, and system-wide gauges (queue depth, payment states, review rate, model calls, cost and cache hits, grounding failures) are read from the database and Redis when scraped, so several API processes report the same values. This avoided a new dependency. OpenTelemetry tracing needs its SDK and is not added without the owner's go-ahead.

## 46. The session is a cookie the page cannot read

Context: the token was in `localStorage` and reading needed no session at all.

Decision: every API route needs a signed-in reviewer. The web server's proxy takes the token out of the sign-in answer, keeps it in an `HttpOnly`, `SameSite=Strict` cookie and adds it as the `Authorization` header, so page images and the progress stream are covered too. A change must come from the same site (`Sec-Fetch-Site`, or `Origin`). The token carries a stamp of the password hash, so a new password ends old sessions without a session table.

Trade-off: there is no list of open sessions to end one by one.

## 47. Whoever makes a bank file never confirms it

A statement confirms payments by itself, so uploading one is as strong as confirming by hand. The rules still decide every line, but a confirmation becomes a suggestion when the uploader made that bank file, or when the statement's own balances do not add up. A reference printed inside a line's text counts like one in its own column when exactly one of ours is there, since it is 34 random characters.

## 48. A credit note has to be approved before it lowers a payment

Linking by invoice number is automatic, so an unread, faked or twice-sent credit note could shrink a payment. It counts only once approved; a suspected copy never counts; one still waiting holds the bank file instead of being ignored; once its invoice is in a bank file it is spent and locked.
