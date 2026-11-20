# Plan: from assessment to a complete accounts payable product

## Gaps found in the review

| Gap | What changes |
|---|---|
| Hard to try: Docker, 6 GB disk, 4 GB memory, a 10 minute build | Prebuilt `api` and `web` images on GitHub Container Registry; a light compose setup (one worker that also runs the scheduler, no heavy OCR queue) is the default; the full setup is `--profile full` |
| The demo shows the weak path first | A first-run screen with one button that loads the demo batch, and a plain sentence that says which extractor is active and what it scored on real receipts |
| Interface looks like a generated dashboard | Rebuilt around the review workstation: manila paper, charcoal ink, one cobalt accent, text navigation, status words, tables instead of stat tiles |
| The name does not match the invoices | Bangladeshi invoices: taka amounts, lakh and crore grouping, Bangla digits, BIN, Mushak 6.3 VAT invoices |
| The product stops at "approved" | Due dates, payment runs, paid status, accounting export (CSV and Tally), notes, people management, inbox import, bulk approval |
| IBM Plex is another project's font | Schibsted Grotesk, Spline Sans Mono, Noto Serif Bengali |

## Feature order

1. Fast, light first run
2. Honest, guided demo
3. Supplier pages
4. Bangladeshi invoices (with their own eval section)
5. What is due, payment runs, paid invoices
6. Accounting export: CSV and Tally XML
7. Reviewer notes with mentions
8. People management for an admin
9. Inbox import from a watched folder (mailbox code ready, off without credentials)
10. Bulk approval of clean invoices

Each one: backend with tests, then the screen, then screenshots, then a commit.

## New tables and columns (migration 0004 onwards)

- `users`: `is_admin`, `active`, `approval_limit` (empty means the role default)
- `invoices`: `supplier_bin`, `bin_evidence`, `payment_run_id`, `paid_at`
- `documents`: `source` (upload, inbox, email, demo), `sender`
- `payment_runs`: name, planned date, status (draft, file_made, paid), creator, the payment file it produced
- `invoice_notes`: invoice, author, text, mentioned usernames, time

## New endpoints

| Method | Path | Purpose |
|---|---|---|
| GET | `/system` | active extractor, model, demo state, inbox state |
| POST | `/demo/load` | loads the demo batch in the background |
| GET | `/suppliers`, `/suppliers/{key}` | directory and one supplier's file |
| GET | `/payables` | unpaid invoices grouped as overdue, this week, later, no due date, with totals per currency |
| GET, POST | `/payment-runs` | list and plan runs |
| GET, PATCH, DELETE | `/payment-runs/{id}` | one run, change a draft, drop a draft |
| POST | `/payment-runs/{id}/file` | the pain.001 or CSV file for the run |
| POST | `/payment-runs/{id}/paid` | mark the run paid |
| GET | `/exports/accounting` | `format=csv` or `format=tally` |
| GET, POST | `/invoices/{id}/notes` | note thread |
| GET | `/notes/mentions` | notes that mention me |
| GET, POST, PATCH | `/users`, `/users/{id}` | people, admin only |
| POST | `/invoices/approve-bulk` | approve several, each under the same rules as one |

## Screens

| Screen | Who is here and what they do first |
|---|---|
| Sign in | A visitor: picks a demo person |
| Inbox (home) | A clerk: sees what arrived and what waits; first run shows the welcome and the demo button |
| To review | A clerk: opens the most serious invoice, or approves several clean ones |
| Workstation | A reviewer: checks each value against the page and approves |
| Due | An approver: sees what is overdue and due this week, and plans a payment run |
| Payment runs | An approver: makes the bank file and marks the run paid |
| Suppliers | Anyone: opens a supplier's file, sees bank details history |
| Documents | Anyone: every file, where it came from, how it was read |
| Search, Match ledger, Compare | unchanged tasks, new look |
| Export | An accountant: downloads CSV or Tally vouchers |
| People | An admin: adds and disables reviewers, sets limits |
| Numbers | Anyone: one table or chart per question |

## Layout idea

A manila folder: the page background is buff paper, each working area is a sheet laid on it,
the navigation is a plain index tab list on the left. The workstation is the centre of the product:
page image on the left like the carbon copy, the values on the right like the ledger.

```
+-----------+--------------------------------------------------+
| Hisab     |  Supplier name                 Needs review       |
| Kitab     |  INV-0042   12,500.00 BDT   due 30 Nov            |
| হিসাব কিতাব|  +-----------------------+  +--------------------+ |
|           |  | page image            |  | Checks             | |
| Files     |  |   [cobalt box]        |  | TOTAL_MATH ...     | |
|  Inbox    |  |                       |  +--------------------+ |
|  Documents|  |                       |  | Values             | |
| Daily work|  |                       |  | Total  [12,500.00] | |
|  To review|  +-----------------------+  +--------------------+ |
|  Due      |                              Notes                 |
|  ...      |                                                   |
| Reports   |                                                   |
|  Numbers  |                                                   |
|           |                                                   |
| Nadia     |                                                   |
| Dark theme  বাংলা  Sign out                                   |
+-----------+--------------------------------------------------+
```

## Type, spacing, corners

- Schibsted Grotesk for the interface, Spline Sans Mono for figures and codes, Noto Serif Bengali for Bangla
- Type scale 12, 13, 14, 16, 20, 26, 34 px; spacing on a 4 px grid
- Corners: 2 px controls, 4 px panels, 0 on table rows; no shadows except the page image

## Motion

- 160 ms cross-fade between pages
- The signature: the evidence box draws onto the page image when a field is selected
- Nothing else moves; reduced motion turns both off
