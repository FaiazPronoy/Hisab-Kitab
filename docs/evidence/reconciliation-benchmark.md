# Bank reconciliation benchmark

Run 2026-11-25 15:19 UTC on commit 40f9874, seed 11, x86_64 Linux, Python 3.12.16. Command: `python -m eval.reconciliation --payments 1000 --seed 11`.

The same matching code as the app (`app/pipeline/reconcile/bank.py`) on 1000 payments and 941 bank lines, 16 kinds of line. Generated data, and the rules and this generator were written by the same person: a perfect score shows the rules do what they were designed to do, not how they fare on a real bank's statements, which will be messier.

| Measure | Value |
|---|---|
| Lines auto-confirmed | 801 |
| Auto-confirm rate (of the lines that should confirm) | 1.0 |
| Auto-confirm precision | 1.0 |
| Auto-confirm recall | 1.0 |
| False auto-confirmations (target 0) | 0 |
| Planted problems caught as exception or unmatched | 88 of 88 (1.0) |
| Sent payments never on a statement, listed as stale | 10 of 10 (listed in all: 88; the rest are payments still waiting on a suggestion or an exception) |

| Kind of line | Should be | n | Right | Rate |
|---|---|---|---|---|
| bank_fee | exception | 11 | 11 | 1.0 |
| bounced | fail | 11 | 11 | 1.0 |
| bulk_run | confirm | 10 | 10 | 1.0 |
| bulk_two_runs | suggest | 10 | 10 | 1.0 |
| clean_invoice_number | confirm | 260 | 260 | 1.0 |
| clean_reference | confirm | 531 | 531 | 1.0 |
| dated_before_file | exception | 11 | 11 | 1.0 |
| duplicate_debit | exception | 11 | 11 | 1.0 |
| lookalike | suggest | 10 | 10 | 1.0 |
| no_payment_record | unmatched | 11 | 11 | 1.0 |
| partial_return | exception | 11 | 11 | 1.0 |
| returned | return | 11 | 11 | 1.0 |
| two_matches | exception | 11 | 11 | 1.0 |
| typo_reference | not confirm | 10 | 10 | 1.0 |
| wrong_beneficiary | exception | 11 | 11 | 1.0 |
| wrong_currency | exception | 11 | 11 | 1.0 |

Right means the expected action and, for an exception, the expected problem name; for a confirmation, exactly the expected payments. Matching took 1.548 s.
