"""What is due counts each debt once: a credit note lowers what is owed, a
suspected duplicate is shown but never added to a total, and the sidebar
badge counts the same overdue invoices the page lists."""
from decimal import Decimal

import pytest

from eval import generator
from tests.integration.test_product import _approved, invoice, pdf, up

pytestmark = pytest.mark.usefixtures("db_ready")
DATE_GROUPS = ("overdue", "this_week", "later", "no_due_date")


def _rows(r, groups=(*DATE_GROUPS, "credits")):
    return {i["id"]: (g, i) for g in groups for i in r[g]["invoices"]}


def _counted(r, group, ccy) -> Decimal:
    return sum((Decimal(i["total"]) for i in r[group]["invoices"]
                if i["currency"] == ccy and i["total"] and not i["duplicate_of"]), Decimal("0"))


def test_a_credit_note_is_a_credit_not_a_payable(client, H, tmp_path):
    bill = _approved(client, H, tmp_path, 870, supplier_name="Wood Mellor Credit Ltd", currency="GBP", due_date="2026-01-10")
    p, _ = pdf(tmp_path, 871, layout="credit_note", supplier_name="Wood Mellor Credit Ltd", currency="GBP")
    credit = invoice(client, H, up(client, H, p)["document_id"])
    assert credit["doc_type"] == "credit_note" and Decimal(credit["total"]) < 0

    r = client.get("/api/v1/payables?today=2026-03-08", headers=H).json()
    where = _rows(r)
    assert where[credit["id"]][0] == "credits"
    assert where[bill["id"]][0] == "overdue"
    # the credit lowers the money owed instead of adding to it
    assert Decimal(r["credits"]["totals"]["GBP"]) < 0
    assert Decimal(r["overdue"]["totals"]["GBP"]) == _counted(r, "overdue", "GBP")
    owed = sum((_counted(r, g, "GBP") for g in DATE_GROUPS), Decimal("0")) + _counted(r, "credits", "GBP")
    assert Decimal(r["net"]["GBP"]) == owed


def test_a_suspected_duplicate_is_listed_once_and_never_counted(client, H, tmp_path):
    p, inv = pdf(tmp_path, 880, supplier_name="Jones Edwards Copy Ltd", currency="USD", due_date="2026-02-20")
    first = invoice(client, H, up(client, H, p)["document_id"])
    copy = tmp_path / "copy_of_p880.pdf"
    generator.render(inv, copy)
    second = invoice(client, H, up(client, H, copy)["document_id"])
    assert second["id"] != first["id"]
    assert any(f["rule_code"] == "DUP_INVOICE" for f in second["findings_list"])

    r = client.get("/api/v1/payables?today=2026-03-08", headers=H).json()
    where = _rows(r)
    assert where[second["id"]][1]["duplicate_of"]["id"] == first["id"]
    assert where[first["id"]][1]["duplicate_of"] is None
    group = where[second["id"]][0]
    assert Decimal(r[group]["totals"]["USD"]) == _counted(r, group, "USD")
    assert r["duplicates_left_out"] >= 1


def test_an_invoice_read_from_a_pdf_and_a_register_is_counted_once(client, H, tmp_path):
    # the demo batch has this: three_invoices.pdf and register.csv list the same invoices
    p, inv = pdf(tmp_path, 885, supplier_name="Register Twin Ltd", currency="USD", due_date="2026-02-25")
    from_pdf = invoice(client, H, up(client, H, p)["document_id"])
    reg = tmp_path / "register_885.csv"
    # a register needs a few rows to be read as one; the other two are other invoices
    reg.write_text("Invoice No;Date;Supplier;Total;Currency\n"
                   "RT-1001;2026-01-02;Register Other Ltd;100,00;USD\n"
                   f"{inv['invoice_number']};{inv['invoice_date']};{inv['supplier_name']};{inv['total'].replace('.', ',')};USD\n"
                   "RT-1002;2026-01-03;Register Third Ltd;200,00;USD", encoding="cp1252")
    doc = client.get(f"/api/v1/documents/{up(client, H, reg)['document_id']}", headers=H).json()
    row_id = next(i["id"] for i in doc["invoices"] if i["invoice_number"] == inv["invoice_number"])

    r = client.get("/api/v1/payables?today=2026-03-08", headers=H).json()
    where = _rows(r)
    assert where[from_pdf["id"]][1]["duplicate_of"] is None
    assert where[row_id][1]["duplicate_of"]["id"] == from_pdf["id"]
    group = where[row_id][0]
    assert Decimal(r[group]["totals"]["USD"]) == _counted(r, group, "USD")


def test_the_badge_counts_what_the_overdue_group_lists(client, H, tmp_path):
    _approved(client, H, tmp_path, 890, due_date="2020-01-15", currency="EUR")
    due = client.get("/api/v1/payables", headers=H).json()
    listed = [i for i in due["overdue"]["invoices"] if not i["duplicate_of"]]
    m = client.get("/api/v1/metrics/summary", headers=H).json()
    assert m["overdue"] == len(listed) >= 1
