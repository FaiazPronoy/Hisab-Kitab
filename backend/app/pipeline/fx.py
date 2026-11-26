"""Taka equivalents from rates an admin types in. No outside call is made.

The newest rate on or before the day is used, and every converted figure
carries the rate and its date so a reader can check it. A currency with no
rate is listed as missing and left out of the taka total, never guessed."""
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy import select

from app.db.models import FxRate

CENT = Decimal("0.01")


@dataclass(frozen=True)
class Rate:
    currency: str
    rate: Decimal
    on: date


def pick(rates: list[Rate], currency: str, day: date) -> Rate | None:
    """The newest rate for the currency dated on or before the day."""
    if currency == "BDT":
        return Rate("BDT", Decimal("1"), day)
    best = None
    for r in rates:
        if r.currency == currency and r.on <= day and (best is None or r.on > best.on):
            best = r
    return best


def to_bdt(amount: Decimal, rate: Rate) -> Decimal:
    return (Decimal(amount) * rate.rate).quantize(CENT, rounding=ROUND_HALF_UP)


def convert_totals(totals: dict[str, str], rates: list[Rate], day: date) -> dict:
    """{currency: amount} to {"lines": [...], "total": "x", "missing": [...]}"""
    lines, missing, total = [], [], Decimal("0.00")
    for ccy, amount in sorted(totals.items()):
        r = pick(rates, ccy, day)
        if r is None:
            missing.append(ccy)
            continue
        bdt = to_bdt(Decimal(amount), r)
        total += bdt
        lines.append({"currency": ccy, "amount": f"{Decimal(amount):.2f}", "bdt": f"{bdt:.2f}",
                      "rate": f"{r.rate.normalize():f}", "rate_date": str(r.on)})
    return {"lines": lines, "total": f"{total:.2f}", "missing": missing}


def load(db) -> list[Rate]:
    return [Rate(r.currency, r.rate_to_bdt, r.rate_date) for r in db.scalars(select(FxRate))]
