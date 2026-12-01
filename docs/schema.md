# Database schema

PostgreSQL 16 with the `vector` and `pg_trgm` extensions. Money is `NUMERIC(18,4)`; ids are UUIDs.

```mermaid
erDiagram
  documents ||--o{ pages : has
  documents ||--o{ invoices : contains
  documents ||--o{ jobs : runs
  documents ||--o{ processing_events : logs
  invoices ||--o{ extracted_fields : has
  invoices ||--o{ line_items : has
  invoices ||--o{ validation_results : has
  invoices ||--o{ corrections : audited_by
  reconciliation_runs ||--o{ reconciliation_items : has
  payment_batches ||--o{ invoices : pays
  payment_runs ||--o{ invoices : plans
  payment_batches ||--o{ payment_items : holds
  invoices ||--o{ payment_items : paid_by
  payment_items ||--o{ payment_events : history
  bank_statements ||--o{ bank_statement_lines : has
  bank_profiles ||--o{ bank_statements : reads
  goods_receipts ||--o{ goods_receipt_lines : has
  invoices ||--o{ invoice_notes : has

  documents {
    uuid id PK
    text sha256 UK
    text filename
    text kind "pdf, image, sheet"
    text role "sheets: invoices, ledger or purchase_orders"
    text source "upload, inbox, email or demo"
    text sender "email address or inbox subfolder"
    text status
    int page_count
    int pages_done
    int pages_failed
    text error_code
  }
  pages {
    uuid document_id PK
    int page_no PK
    text source "text_layer, ocr, sheet"
    text status
    int attempts
    text text
    text layout "numbered lines sent to the LLM"
    jsonb words "t, x0, y0, x1, y1, c, line_id"
    jsonb lines "line id to box"
    float ocr_conf
    text content_hash "OCR cache key"
    tsvector tsv
  }
  invoices {
    uuid id PK
    uuid document_id FK
    int page_start
    int page_end
    text sheet_name
    int row_index
    text status
    text invoice_number
    text invoice_number_norm
    date invoice_date
    text supplier_norm
    numeric subtotal
    numeric tax
    numeric total
    text currency
    text bank_account "IBAN or account read from the page"
    jsonb bank_evidence
    text supplier_bin "13 digit BIN, Bangladeshi VAT invoices"
    jsonb bin_evidence
    uuid payment_run_id FK
    timestamptz paid_at
    text approved_by
    timestamptz approved_at
    uuid payment_batch_id FK
    int version "optimistic locking"
    tsvector search_tsv
    vector embedding "384"
  }
  extracted_fields {
    uuid invoice_id FK
    text name
    text value_raw
    text value_norm
    float confidence
    int page_no
    text line_id
    jsonb bbox
    text evidence_quote
    text source "llm, vision, sheet, rule, user"
    text null_reason
    bool verified
  }
  line_items {
    uuid invoice_id FK
    int idx
    text description
    numeric quantity
    numeric unit_price
    numeric amount
    jsonb evidence
  }
  validation_results {
    uuid invoice_id FK
    text rule_code
    text severity
    text field
    text expected
    text actual
    uuid related_invoice_id
  }
  corrections {
    uuid invoice_id FK
    text field
    text old_value
    text new_value
    text reason
    text corrected_by
  }
  reconciliation_items {
    uuid run_id FK
    text category
    text field
    text left_value
    text right_value
    text delta
    jsonb left_ref
    jsonb right_ref
  }
  payment_batches {
    uuid id PK
    text format "pain001 or csv"
    int invoice_count
    jsonb totals "per currency"
    text filename
    text content
    text created_by
  }
  users {
    int id PK
    text username UK
    text name
    text role "clerk or approver"
    text password_hash "scrypt"
    bool is_admin
    bool active
    numeric approval_limit "empty means the role default"
  }
  payment_runs {
    uuid id PK
    text name
    date planned_date
    text status "draft, then from its items: file_made, sent, partly_confirmed, confirmed, needs_attention, cancelled"
    text created_by
    uuid batch_id "the bank file it produced"
    text paid_by
    timestamptz paid_at
  }
  payment_items {
    uuid id PK
    uuid batch_id FK
    uuid run_id FK
    uuid invoice_id FK
    text end_to_end_id UK "HK and 32 hex digits, 34 characters"
    numeric amount
    text currency
    text status "file_created, sent, confirmed, failed, exception, returned, cancelled"
    text source "bank_file, legacy_manual, legacy_file"
    text created_by "who made the bank file"
    timestamptz sent_at
    timestamptz confirmed_at
    timestamptz failed_at
  }
  payment_events {
    bigint id PK
    uuid payment_item_id FK
    text event_type
    text from_state
    text to_state
    text actor_name
    text source
    text reason
    jsonb payload
    timestamptz created_at
    text prev_hash
    text event_hash UK "SHA-256"
  }
  invoice_notes {
    int id PK
    uuid invoice_id FK
    text author
    text body
    jsonb mentions "usernames"
  }
  supplier_labels {
    int id PK
    text supplier_norm
    text field
    text label
    int hits
  }
  supplier_aliases {
    text alias_norm PK
    text supplier_norm
    text supplier_name
  }
```

Also `jobs`, `processing_events` (stage timeline per document and page), `failed_tasks` (dead letters) and `llm_calls` (prompt version, model, input hash, tokens, cost, latency, cached structured answer; no document text).

## Indexes

- `documents.sha256` unique (idempotent uploads)
- `invoices (supplier_norm, invoice_number_norm)` for duplicate lookups
- partial index on `invoices.created_at WHERE status = 'needs_review'` for the review queue
- GIN on `invoices.search_tsv` and `pages.tsv`
- trigram GIN on `supplier_norm` and `invoice_number_norm`
- HNSW (`vector_cosine_ops`) on `invoices.embedding`

## Payments

- `payment_items` has a partial unique index `ux_payment_items_active_invoice` on `invoice_id` where the status is `file_created`, `sent`, `exception` or `confirmed`, so an invoice can never have two live payments. A failed, cancelled or returned payment frees the invoice to be planned again.
- `payment_events` is append-only: a trigger raises on `UPDATE`, `DELETE` and `TRUNCATE`. Each row stores `prev_hash` and `event_hash = SHA-256(canonical JSON of the row + prev_hash)`; the first row's `prev_hash` is 64 zeros. Writers take `pg_advisory_xact_lock` before reading the last hash, so the chain never forks.
- `invoices.paid_at` is set only when a payment item becomes `confirmed`, and cleared when it is `returned`.
- Migration 0007 turns every invoice already in a bank file into one payment item: `confirmed` with source `legacy_manual` if the old button marked it paid, otherwise `file_created` with source `legacy_file`. Runs marked `paid` become `confirmed`. Downgrading turns them back.

## Bank statements

- `bank_profiles`: one row per bank layout, `mapping` is `{field: header text}`.
- `bank_statements`: one per upload, with the account, opening and closing balances, `balance_ok` (empty when the file prints no balances), `lines_added` and `lines_known`.
- `bank_statement_lines`: `fingerprint` is unique: SHA-256 of account, booking date, amount, currency, bank reference, EndToEndId, counterparty account and description, plus the line's place among identical ones in its file. `amount` is negative for money out. `status` is new, confirmed, suggested, exception, unmatched, returned, failed, ignored or resolved; `tier`, `problem`, `reason` and `evidence` say why.

## Three-way match

- `purchase_order_lines`: one ordered item (`po_key` is the PO number in upper-case letters and digits, `description`, `quantity`, `unit_price`, `source` file and row).
- `goods_receipts` and `goods_receipt_lines`: a goods received note and its items; `(grn_number, po_key)` is unique, so the same note uploaded twice is stored once.

## Credit notes and withholding

- `invoices.related_invoice_number` and `related_evidence`: the original invoice a credit or debit note names, with its line on the page. `applied_to_invoice_id`: the open invoice a credit note is set against.
- `supplier_withholding`: per supplier, `vds_code`, `tds_code` (keys of `config/withholding.yaml`) and `has_psr`.
- `payment_items.gross`, `vds`, `tds`: for a taka payment with withholding, `amount = gross - vds - tds`.

## Payment terms and approvals

- `invoices.payment_terms` (the printed terms with their line) and `invoices.terms_due_date` (worked out only when no due date is printed; `due_date` stays empty).
- `approval_rules`, `delegations` and `invoice_approvals` (one row per approval step given, unique per invoice and step, with `on_behalf_of` when a delegate gave it).

## Exchange rates

- `fx_rates`: `currency`, `rate_to_bdt` (`NUMERIC(18,6)`, taka for one unit), `rate_date`, `source`, `set_by`. Typed in by an admin; the newest rate on or before a day is used. Migration 0014 adds the table only.

## Run record

- `invoices.run_record` (JSONB, migration 0015): how the invoice was read, `provider`, `models`, `prompt_versions`, `prompt_hash` (a hash of every prompt text), `schema_version` (a hash of the answer schema), `calls`, `cached_calls`, `purposes`, `tokens_in`, `tokens_out`, `cost_usd`, `model_ms`, `total_ms`, `read_at`. Empty for spreadsheet rows and invoices read before 0015.

## Who uploaded a statement

- `bank_statements.uploaded_by_id` (migration 0016): the person, by id, so whoever made a bank file cannot confirm it with their own upload.
- `ix_validation_results_related` (migration 0017): partial index on `validation_results.related_invoice_id`, read when an invoice is checked again or removed.

## Load run

`python -m eval.load --invoices 5000` on 1 December 2026, in its own database: 5000 invoices, 20 calls a route from 4 callers at once, one API process, x86_64, 8 CPUs in the container, Python 3.12.16. The laptop was doing other work, so read the times as rough and the query counts as exact. "Before" is the code that loaded rows one at a time.

| Route | Queries before | Queries after | p50 ms before | p50 ms after | p95 ms before | p95 ms after |
|---|---|---|---|---|---|---|
| `/review-queue?limit=200` | 401 | 2 | 4630 | 588 | 6018 | 830 |
| `/payables` | 16 | 11 | 14708 | 3346 | 15720 | 4107 |
| `/metrics/summary` | 24 | 12 | 8363 | 1607 | 12063 | 2258 |
| `/reports/ageing` | 13 | 4 | 7622 | 2219 | 8732 | 2979 |
| `/suppliers` | 2 | 2 | 3121 | 811 | 4058 | 1548 |
| `/reconciliation` | 805 | 7 | 10118 | 1057 | 11220 | 1893 |
| `/payment-runs` | 117 | 3 | 2417 | 181 | 2711 | 262 |
| `/search?q=widget` | 2 | 2 | 236 | 209 | 310 | 366 |
| `/invoices?limit=100` | 101 | 2 | 1556 | 428 | 2120 | 778 |
| `/documents` | 1 | 1 | 243 | 168 | 288 | 225 |

What changed: lists read findings, documents and payments in one query each and leave evidence columns and the embedding behind; sums and counts read plain rows; What is due lists at most 500 invoices a group while its totals cover them all; and the new index took the lookup of findings that point at an invoice from 86.541 ms (sequential scan) to 0.057 ms. Plans are in `docs/evidence/load-before.json` and `load-after.json`.
