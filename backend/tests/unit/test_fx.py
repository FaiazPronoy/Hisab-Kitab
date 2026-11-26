"""Taka equivalents: the newest rate on or before the day, rounded half up to the paisa."""
from datetime import date
from decimal import Decimal

from app.pipeline import fx

RATES = [fx.Rate("EUR", Decimal("130.25"), date(2026, 11, 1)), fx.Rate("EUR", Decimal("131.5"), date(2026, 11, 20)),
         fx.Rate("USD", Decimal("122.005"), date(2026, 11, 1))]


def test_the_newest_rate_on_or_before_the_day_is_used():
    assert fx.pick(RATES, "EUR", date(2026, 11, 19)).rate == Decimal("130.25")
    assert fx.pick(RATES, "EUR", date(2026, 11, 20)).rate == Decimal("131.5")
    assert fx.pick(RATES, "EUR", date(2026, 10, 31)) is None  # a later rate is never used for an earlier day
    assert fx.pick(RATES, "GBP", date(2026, 12, 1)) is None


def test_taka_needs_no_rate_and_rounding_is_half_up():
    assert fx.pick([], "BDT", date(2026, 1, 1)).rate == Decimal("1")
    assert fx.to_bdt(Decimal("0.10"), fx.Rate("USD", Decimal("122.005"), date(2026, 11, 1))) == Decimal("12.20")
    assert fx.to_bdt(Decimal("0.30"), fx.Rate("USD", Decimal("122.005"), date(2026, 11, 1))) == Decimal("36.60")  # 36.6015
    assert fx.to_bdt(Decimal("1.00"), fx.Rate("X", Decimal("0.125"), date(2026, 1, 1))) == Decimal("0.13")


def test_a_currency_without_a_rate_is_missing_not_guessed():
    out = fx.convert_totals({"EUR": "100.00", "GBP": "50.00", "BDT": "1000.00"}, RATES, date(2026, 11, 25))
    assert out["missing"] == ["GBP"]
    assert out["total"] == "14150.00"  # 100 x 131.5 + 1000
    eur = next(x for x in out["lines"] if x["currency"] == "EUR")
    assert eur == {"currency": "EUR", "amount": "100.00", "bdt": "13150.00", "rate": "131.5", "rate_date": "2026-11-20"}
