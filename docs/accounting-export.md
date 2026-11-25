# Accounting export

`GET /api/v1/exports/accounting?format=csv|tally&status=approved|paid|all&date_from=&date_to=`

Only approved invoices are exported. `approved` means approved and not paid yet, `paid` means paid through a payment run, `all` is both. Ledger rows and purchase orders are never exported.

## CSV

One row per invoice. Credit notes carry negative amounts. Cells that start with `=`, `+`, `-` or `@` are prefixed with `'` so a spreadsheet does not run them as formulas.

| Column | From | Notes |
|---|---|---|
| invoice_id | invoice id | the id used everywhere in the API |
| supplier | supplier name as printed (or as corrected) | |
| supplier_bin | seller's BIN | Bangladeshi VAT invoices only |
| invoice_number, invoice_date, due_date, currency | the invoice | dates as YYYY-MM-DD |
| net | total less VAT | so net + vat = total, to the paisa |
| vat | tax on the invoice | 0 when none is printed |
| total | total on the invoice | |
| status | approved or paid | |
| approved_by | the reviewer who approved it | |
| paid_on | date the payment run was marked paid | |
| payment_run | name of the run that paid it | |

## Tally (XML vouchers)

The file is a Tally `Import Data` envelope for the company in `TALLY_COMPANY`. Import it in Tally with Gateway of Tally, Import, Vouchers. The ledgers must exist in the company first: one per supplier (named exactly as the supplier), plus the ledgers in the settings below.

| Invoice | Voucher | Entries (Tally sign: debit is negative with ISDEEMEDPOSITIVE Yes) |
|---|---|---|
| approved invoice | Purchase, dated the invoice date, number and reference = invoice number | supplier credit = total; `TALLY_PURCHASE_LEDGER` debit = total less VAT; `TALLY_VAT_LEDGER` debit = VAT |
| paid invoice | the Purchase voucher above, plus a Payment voucher dated the paid date, number `PAY-<invoice number>` | supplier debit = total; `TALLY_BANK_LEDGER` credit = total |
| credit note | Debit Note | the Purchase entries with debit and credit swapped |

Every voucher balances: the purchase and VAT lines add up to the total. The narration carries the invoice number and the seller's BIN.

Only invoices in `TALLY_CURRENCY` (BDT by default) are written, because a foreign-currency voucher needs an exchange rate the invoice does not carry. The response headers `X-Vouchers` and `X-Skipped` say how many invoices were written and left out.

| Setting | Default |
|---|---|
| `TALLY_COMPANY` | Demo Trading Ltd |
| `TALLY_CURRENCY` | BDT |
| `TALLY_PURCHASE_LEDGER` | Purchase Accounts |
| `TALLY_VAT_LEDGER` | Input VAT |
| `TALLY_BANK_LEDGER` | Bank Account |

## Withholding on a payment voucher

When the confirmed payment withheld VAT or tax at source, the Payment voucher debits the supplier with what the bank sent plus what was withheld, and credits three ledgers: the bank (`TALLY_BANK_LEDGER`) with what the bank sent, `TALLY_VDS_LEDGER` with the VAT deducted at source and `TALLY_TDS_LEDGER` with the tax deducted at source. The voucher balances to the paisa. Only confirmed payments become Payment vouchers.
