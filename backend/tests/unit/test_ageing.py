"""The ageing buckets at their edges, credit notes, currencies kept apart."""
from datetime import date, timedelta
from decimal import Decimal as D

import pytest

from app.pipeline.ageing import Open, age, bucket

AS_OF = date(2026, 12, 31)


@pytest.mark.parametrize("days, expected", [
    (-5, "current"), (0, "current"), (1, "1_30"), (30, "1_30"), (31, "31_60"), (60, "31_60"),
    (61, "61_90"), (90, "61_90"), (91, "over_90"), (400, "over_90"),
])
def test_bucket_edges(days, expected):
    assert bucket(days) == expected


def due(days_late):
    return AS_OF - timedelta(days=days_late)


def test_suppliers_buckets_totals_and_a_credit_note():
    items = [
        Open("Padma Traders", "BDT", D("1000.00"), due(10), None),
        Open("Padma Traders", "BDT", D("500.00"), due(45), None),
        Open("Padma Traders", "BDT", D("-200.00"), due(10), None),  # a credit note lowers the debt
        Open("Meghna Steel", "BDT", D("2500.00"), due(-3), None),
        Open("Meghna Steel", "BDT", D("100.00"), None, due(100)),  # no due date: due on its invoice date
        Open("Wood Mellor", "GBP", D("300.00"), due(95), None),
    ]
    out = age(items, AS_OF)
    assert set(out) == {"BDT", "GBP"}
    bdt = {r["supplier"]: r for r in out["BDT"]["suppliers"]}
    assert bdt["Padma Traders"]["buckets"] == {"current": "0.00", "1_30": "800.00", "31_60": "500.00", "61_90": "0.00", "over_90": "0.00"}
    assert bdt["Padma Traders"]["total"] == "1300.00"
    assert bdt["Meghna Steel"]["buckets"]["over_90"] == "100.00" and bdt["Meghna Steel"]["no_due_date"] == 1
    assert out["BDT"]["totals"] == {"current": "2500.00", "1_30": "800.00", "31_60": "500.00", "61_90": "0.00", "over_90": "100.00"}
    assert out["BDT"]["total"] == "3900.00"
    assert out["GBP"]["totals"]["over_90"] == "300.00"
    # the largest balance first, as an accountant reads it
    assert [r["supplier"] for r in out["BDT"]["suppliers"]] == ["Meghna Steel", "Padma Traders"]
