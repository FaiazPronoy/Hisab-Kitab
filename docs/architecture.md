# Architecture

## System context (C4 level 1)

```mermaid
flowchart LR
  clerk([Clerk]) --> HK
  approver([Approver]) --> HK
  admin([Admin]) --> HK
  supplier([Supplier]) -->|invoices by mail or upload| HK
  HK[Hisab Kitab<br/>accounts payable for invoices in English and Bangla]
  HK -->|pain.001 or CSV bank file| bank[(Bank)]
  bank -->|camt.053 or CSV statement| HK
  HK -->|Tally XML or CSV| books[(Accounting system)]
  HK -.->|page text, only with LLM_PROVIDER=gemini| llm[Gemini API]
```

## Containers (C4 level 2)

```mermaid
flowchart TB
  subgraph browser[Browser]
    ui[Next.js pages<br/>no secret in the bundle]
  end
  subgraph web[web container]
    proxy[Next.js server<br/>proxy /api/v1, adds the API key]
  end
  subgraph api_c[api container]
    api[FastAPI<br/>REST, SSE, /metrics, /ready]
  end
  subgraph workers[worker containers]
    w1[Celery worker<br/>ingest, OCR, extract, validate]
    beat[scheduler<br/>stuck jobs, inbox, reminders]
  end
  pg[(PostgreSQL 16<br/>pgvector, pg_trgm)]
  redis[(Redis<br/>queues, progress)]
  files[(File storage)]
  ui --> proxy --> api
  api --> pg
  api --> redis
  api --> files
  redis --> w1
  beat --> redis
  w1 --> pg
  w1 --> files
  w1 -.-> llm[Gemini API, optional]
```

## Upload to approval (sequence)

```mermaid
sequenceDiagram
  actor C as Clerk
  participant W as Web proxy
  participant A as API
  participant R as Redis
  participant K as Worker
  participant D as PostgreSQL
  actor P as Approver
  C->>W: upload PDF
  W->>A: POST /documents (adds API key)
  A->>D: document row, SHA-256, size and type checks
  A->>R: enqueue ingest
  A-->>C: 202 with document id
  R->>K: ingest, then page ranges
  K->>D: pages: text layer or OCR
  K->>K: extract (rules or model), ground every value on its line
  K->>D: invoice, fields with quotes, run record
  K->>D: validation findings, route to auto_validated or needs_review
  K-->>R: progress events
  R-->>C: SSE progress through the proxy
  C->>A: open invoice, fix a field (PATCH with version)
  A->>D: correction row, re-validate
  P->>A: approve
  A->>D: limit, four eyes, bank change, approval rules
  A-->>P: approved, or waiting for the next step
```

## Components

```mermaid
flowchart LR
  UI[Next.js web app] -->|REST, SSE| API[FastAPI]
  IN[Inbox folder or mailbox] -->|every minute| W
  API --> PG[(PostgreSQL 16<br/>pgvector, pg_trgm, tsvector)]
  API --> FS[(File storage<br/>UUID keys)]
  API -->|enqueue| R[(Redis)]
  R --> W[Celery workers]
  W --> PG
  W --> FS
  W --> LLM[LLM API<br/>Gemini or mock]
  W -.progress pub/sub.-> R
  R -.events.-> API
```

`api` and `worker` are the same image with different commands, published to GitHub Container Registry by CI. Workers are stateless; `docker compose up --scale worker=4` adds capacity. In the default light setup one worker reads every queue and also runs the scheduler (the stuck-job sweep and the inbox read); `--profile full` adds a worker for large scans only.

## Pipeline

```mermaid
flowchart TD
  U[Upload: size cap, magic bytes, SHA-256] -->|same hash| DUP[return existing document]
  U --> ING[ingest: open test, page count, encryption, bombs]
  ING -->|failure| FAIL[failed with error_code, no retry]
  ING -->|PDF or image| FAN[fan out page ranges of 20]
  ING -->|spreadsheet| SH[register mode: parse rows in code<br/>form mode: cells as lines]
  FAN --> P[per page: text layer or OCR<br/>3 tries, then page marked failed]
  P -->|last page done, atomic counter| FIN[finalize]
  FIN --> SEG[split into invoices]
  SEG --> EX[extract: hints, one LLM call, grounding, normalization]
  EX --> VAL[validate: rules, duplicates, routing]
  SH --> VAL
  VAL --> IDX[index: tsvector and embedding]
```

Queues: `ingest`, `ocr`, `ocr_heavy` (scans over 60 pages), `extract`, `index`.

## Per page decision

```mermaid
flowchart LR
  A[PDF page] --> B{text layer has 40+ real chars,<br/>85%+ normal characters,<br/>no image over 85% of page?}
  B -->|yes| T[text layer words with boxes]
  B -->|no| R[render at 220 DPI]
  R --> O1[RapidOCR raw]
  O1 -->|mean conf under 0.68| PRE[conditional preprocess:<br/>upscale, deskew, CLAHE, denoise]
  PRE --> O2[RapidOCR again]
  O2 -->|still low| O3[Tesseract]
```

## Status models

```mermaid
stateDiagram-v2
  [*] --> queued
  queued --> processing
  processing --> done
  processing --> needs_review
  processing --> completed_with_errors: a page failed after 3 tries
  processing --> failed: file problem
  completed_with_errors --> processing: reprocess failed pages
  failed --> queued: reprocess all
```

Invoice: `extracted` then `auto_validated` or `needs_review`, then `approved` by a reviewer. A correction to an approved invoice sends it back to `needs_review` until approved again; once it is in a payment file it cannot be changed. Rows of a payment ledger get `ledger` and are never reviewed.

Job: `queued`, `running`, `succeeded` or `failed`. Transient errors (LLM 429 and 5xx, timeouts, network) retry with exponential backoff and jitter up to 3 times; failures are kept in `failed_tasks`.

## After review

```mermaid
flowchart LR
  F[Reviewer fixes a field] --> L[Label before the value is stored for the supplier]
  L --> N[Next invoice from that supplier]
  N --> G{Value under the label passes grounding?}
  G -- yes --> K[Kept, marked learned]
  G -- no --> E[Field stays empty, goes to review]
  A[Approved invoice] --> H[Supplier history: bank account, usual amount, currency]
  H --> R[Checks on the next invoice]
  A --> D[What is due: overdue, this week, later]
  D --> RN[Payment run with a planned date]
  RN --> P[Bank file, pain.001 or CSV]
  P --> X[Invoice locked]
  X --> PD[Run marked paid]
  A --> T[Accounting export: CSV or Tally vouchers]
  PD --> T
```

A clerk approves under `APPROVAL_LIMIT`, or under their own limit if an admin set one; an approver is needed above it, and not the same person who changed the amounts. Bulk approval runs the same rules invoice by invoice and skips any invoice with an error. Ledger spreadsheets skip this path entirely: their rows only feed reconciliation.

## What leaves the machine when Gemini is on

With `LLM_PROVIDER=mock` (the default for tests, the CI gate and the offline demo) nothing is sent anywhere: the rule parser, OCR, validation and search all run locally. With `LLM_PROVIDER=gemini`, every model call goes through `call_structured()` in `backend/app/pipeline/extract/providers.py`, and these are the only things sent to Google:

| Call (`purpose`) | Sent | When |
|---|---|---|
| `extract`, `extract_items` | the text of the invoice pages, each line prefixed with its line id, plus pattern-matched hints (candidate numbers, dates, amounts). Wrapped in `<untrusted_document>` | every invoice segment; `extract_items` only for invoices longer than the long-segment limit |
| `missing_<field>` | the same page text, asking for one field | when a key field came back empty |
| `vision` | a PNG image of the first page | only when OCR confidence is low and the total or invoice number is still missing |
| `boundary` | the text of two neighbouring pages | when a multi-page PDF may hold more than one invoice |
| `columns` | a spreadsheet's header row and up to five sample rows | when the header names are not in the synonym list |
| `ask` | the question typed in Ask the ledger, today's date and the supplier names on file | each question, when a provider is set |

Never sent: the database, earlier invoices, bank account history, approval or payment data, user names, passwords or the API key of this app. A page's text can contain whatever the supplier printed, including bank details, so a team that must not send those should keep `LLM_PROVIDER=mock`. Each answer is cached by a hash of the prompt version, model and input, so the same page is not sent twice. Every call is recorded in `llm_calls` (purpose, model, prompt version, input hash, tokens, cost, time, and the structured answer for the cache, whose quotes are short pieces of the page; the page text itself is not stored there), and each invoice keeps its own run record (provider, model, prompt hash, schema version, tokens, cost, time), shown on the invoice under "How this was read".
