"""Payment terms read from the page, and the due date and discount they give."""
from datetime import date
from decimal import Decimal

from app.pipeline.extract.terms import discount, due_from_terms, find


def lines(*texts):
    return [{"id": f"P1:L{k + 1}", "text": t, "bbox": [0, 0, 1, 1]} for k, t in enumerate(texts)]


def test_discount_terms_are_read_with_their_line():
    t = find(lines("Invoice No: 5", "Terms: 2/10 Net 30"))
    assert (t["discount_pct"], t["discount_days"], t["net_days"], t["line_id"]) == ("2", 10, 30, "P1:L2")
    assert find(lines("Terms 1.5/15 n/45"))["net_days"] == 45


def test_plain_terms_are_read():
    assert find(lines("Payment terms: Net 45"))["net_days"] == 45
    assert find(lines("Thank you for your business. Payment within 30 days."))["net_days"] == 30
    assert find(lines("Invoice total 1,200.00")) is None


def test_a_ratio_that_is_not_terms_is_not_read_as_terms():
    # 30/10 is not "2% in 10 days"; and the discount days must come before the net days
    got = find(lines("Size 30/10 net 5"))
    assert got["discount_pct"] is None and got["net_days"] == 5


def test_due_date_and_discount():
    t = {"net_days": 30, "discount_pct": "2", "discount_days": 10}
    assert due_from_terms(date(2026, 11, 1), t) == date(2026, 12, 1)
    d = discount(date(2026, 11, 1), Decimal("12500.00"), t, today=date(2026, 11, 5))
    assert d == {"pct": "2", "deadline": "2026-11-11", "saves": "250.00", "days_left": 6}
    assert discount(date(2026, 11, 1), Decimal("12500.00"), t, today=date(2026, 11, 12)) is None
