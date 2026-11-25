"""An invoice that prints only its terms gets a due date from them, and What is
due shows the early-payment discount while it is still open."""
from datetime import date, timedelta
from decimal import Decimal

import pytest

from tests.integration.test_product import invoice, pdf, up

pytestmark = pytest.mark.usefixtures("db_ready")


def test_terms_give_the_due_date_and_the_discount(client, H, tmp_path):
    p, src = pdf(tmp_path, 1800, supplier_name="Terms Test Traders", currency="GBP", due_date=None, terms="Terms: 2/10 Net 30")
    inv = invoice(client, H, up(client, H, p)["document_id"])
    assert inv["due_date"] is None, "no due date is printed, so none is read"
    assert inv["payment_terms"]["net_days"] == 30 and inv["payment_terms"]["quote"] == "2/10 Net 30"
    issued = date.fromisoformat(inv["invoice_date"])
    assert inv["terms_due_date"] == (issued + timedelta(days=30)).isoformat()

    today = issued + timedelta(days=3)
    r = client.get(f"/api/v1/payables?today={today}", headers=H).json()
    row = next(i for g in ("overdue", "this_week", "later", "no_due_date") for i in r[g]["invoices"] if i["id"] == inv["id"])
    assert row["due_from_terms"] is True and row["due_date"] == inv["terms_due_date"]
    saves = (Decimal(inv["total"]) * Decimal("0.02")).quantize(Decimal("0.01"))
    assert row["discount"] == {"pct": "2", "deadline": (issued + timedelta(days=10)).isoformat(), "saves": f"{saves:.2f}", "days_left": 7}

    later = client.get(f"/api/v1/payables?today={issued + timedelta(days=11)}", headers=H).json()
    row = next(i for g in ("overdue", "this_week", "later", "no_due_date") for i in later[g]["invoices"] if i["id"] == inv["id"])
    assert row["discount"] is None
