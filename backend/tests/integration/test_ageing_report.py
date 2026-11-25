"""The ageing report through the API, and its CSV."""
from decimal import Decimal

import pytest

from tests.integration.test_product import _approved, invoice, pdf, up

pytestmark = pytest.mark.usefixtures("db_ready")


def test_ageing_buckets_a_supplier_and_takes_off_its_credit_note(client, H, tmp_path):
    _approved(client, H, tmp_path, 1400, supplier_name="Ageing Test Traders", currency="EUR", due_date="2026-10-15")
    _approved(client, H, tmp_path, 1401, supplier_name="Ageing Test Traders", currency="EUR", due_date="2026-12-20")
    p, _ = pdf(tmp_path, 1402, layout="credit_note", supplier_name="Ageing Test Traders", currency="EUR")
    credit = invoice(client, H, up(client, H, p)["document_id"])
    r = client.get("/api/v1/reports/ageing?as_of=2026-12-01", headers=H).json()
    eur = r["currencies"]["EUR"]
    row = next(x for x in eur["suppliers"] if x["supplier"] == "Ageing Test Traders")
    assert Decimal(row["buckets"]["31_60"]) > 0 and Decimal(row["buckets"]["current"]) > 0
    # the credit note sits in the bucket of its own date as a negative amount
    total = sum(Decimal(v) for v in row["buckets"].values())
    assert Decimal(row["total"]) == total
    # the credit note is dated 2026-04-22 by the generator, so it lands over 90 days as a negative amount
    assert credit["doc_type"] == "credit_note" and credit["due_date"] == "2026-04-22"
    assert Decimal(row["buckets"]["over_90"]) == -abs(Decimal(credit["total"]))


def test_ageing_csv_is_safe_to_open_in_a_spreadsheet(client, H, tmp_path):
    _approved(client, H, tmp_path, 1410, supplier_name="=HYPERLINK(1) Ltd", currency="GBP", due_date="2026-09-01")
    text = client.get("/api/v1/reports/ageing.csv?as_of=2026-12-01", headers=H).text
    lines = text.strip().splitlines()
    assert lines[0].startswith("currency,supplier,Current,1 to 30")
    assert any(x.startswith("GBP,'=HYPERLINK") for x in lines) and any(x.startswith("GBP,Total,") for x in lines)
