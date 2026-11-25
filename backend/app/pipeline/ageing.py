"""Accounts payable ageing: what we owe each supplier, by how long it is past due.

Buckets are the usual ones: current (not yet due), 1 to 30, 31 to 60, 61 to 90
and over 90 days past due. An invoice with no due date printed is taken as due
on its invoice date (due on receipt), and says so. A credit note counts as a
negative amount in the bucket of its own date, so it lowers what is owed to
that supplier. Money stays Decimal; each currency is aged on its own."""
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

BUCKETS = ("current", "1_30", "31_60", "61_90", "over_90")
ZERO = Decimal("0.00")


@dataclass
class Open:
    supplier: str
    currency: str
    amount: Decimal  # negative for a credit note
    due: date | None
    invoice_date: date | None


def bucket(days_past_due: int) -> str:
    if days_past_due <= 0:
        return "current"
    if days_past_due <= 30:
        return "1_30"
    if days_past_due <= 60:
        return "31_60"
    if days_past_due <= 90:
        return "61_90"
    return "over_90"


def age(items: list[Open], as_of: date) -> dict:
    """{currency: {"suppliers": [{supplier, buckets, total, no_due_date}], "totals": {...}, "total": x}}"""
    table: dict = defaultdict(lambda: defaultdict(lambda: {b: ZERO for b in BUCKETS}))
    guessed: dict = defaultdict(int)
    for it in items:
        when = it.due or it.invoice_date
        if when is None:
            b = "current"
        else:
            b = bucket((as_of - when).days)
        if it.due is None:
            guessed[(it.currency, it.supplier)] += 1
        table[it.currency][it.supplier][b] += it.amount
    out = {}
    for ccy in sorted(table):
        rows = []
        totals = {b: ZERO for b in BUCKETS}
        for sup in sorted(table[ccy], key=lambda s: (-sum(table[ccy][s].values()), s)):
            bk = table[ccy][sup]
            for b in BUCKETS:
                totals[b] += bk[b]
            rows.append({"supplier": sup, "buckets": {b: f"{bk[b]:.2f}" for b in BUCKETS},
                         "total": f"{sum(bk.values(), ZERO):.2f}", "no_due_date": guessed[(ccy, sup)]})
        out[ccy] = {"suppliers": rows, "totals": {b: f"{v:.2f}" for b, v in totals.items()},
                    "total": f"{sum(totals.values(), ZERO):.2f}"}
    return out
