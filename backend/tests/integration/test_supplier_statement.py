"""A supplier's statement of account against our books: invoices, a credit
note and a confirmed payment, from a sheet and from a digital PDF."""
import random
from decimal import Decimal

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from app.db.session import SessionLocal
from app.pipeline import payment_state
from eval import generator
from tests.integration.test_product import _approved, invoice, pdf, up

pytestmark = pytest.mark.usefixtures("db_ready")
HEAD = ("Date", "Invoice No", "Description", "Debit", "Credit")


def _books(client, H, tmp_path, seed, supplier):
    """Three invoices, a credit note and one confirmed payment for invoice a."""
    rng = random.Random(seed)
    a = _approved(client, H, tmp_path, seed, supplier_name=supplier, currency="GBP", iban=generator.iban(rng))
    b = _approved(client, H, tmp_path, seed + 1, supplier_name=supplier, currency="GBP")
    c = _approved(client, H, tmp_path, seed + 2, supplier_name=supplier, currency="GBP")
    p, _ = pdf(tmp_path, seed + 3, layout="credit_note", supplier_name=supplier, currency="GBP")
    cn = invoice(client, H, up(client, H, p)["document_id"])
    run = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2099-12-01", "invoice_ids": [a["id"]]}).json()
    client.post(f"/api/v1/payment-runs/{run['id']}/file", headers=H, json={"format": "pain001"})
    client.post(f"/api/v1/payment-runs/{run['id']}/sent", headers=H)
    item = client.get(f"/api/v1/payment-runs/{run['id']}", headers=H).json()["items"][0]
    with SessionLocal() as db:
        payment_state.move(db, item["id"], "confirmed", "Bank statement", None, "bank_statement", "test")
        db.commit()
    return a, b, c, cn, item


def _rows(a, b, cn, item):
    """Their side: a agrees, b is 10.00 higher, one invoice we never got, our payment and the credit note."""
    wrong = f"{Decimal(b['total']) + Decimal('10.00'):.2f}"
    return [(a["invoice_date"], a["invoice_number"], "Invoice", a["total"], ""),
            (b["invoice_date"], b["invoice_number"], "Invoice", wrong, ""),
            ("2026-10-03", "INV-NOT-OURS-9", "Invoice", "500.00", ""),
            ("2026-12-02", "PAY-1", f"Payment received for {a['invoice_number']}", "", item["amount"]),
            ("2026-10-05", cn["invoice_number"], "Credit note", "", f"{abs(Decimal(cn['total'])):.2f}")]


def _check(result, a, b, c):
    cats: dict = {}
    for it in result["items"]:
        cats.setdefault(it["category"], []).append(it)
    assert result["kind"] == "supplier_statement"
    assert any(x["left_ref"]["invoice_id"] == a["id"] for x in cats["matched"])
    assert any(x["left_ref"]["invoice_id"] == b["id"] and Decimal(x["delta"]) == Decimal("-10.00") for x in cats["amount_mismatch"])
    assert any(x["right_value"] == "INV-NOT-OURS-9" for x in cats["missing_in_invoices"])
    assert "payment_not_on_statement" not in cats and "credit_note_not_on_statement" not in cats
    assert any(x["left_ref"]["invoice_id"] == c["id"] for x in cats["missing_in_ledger"])
    assert len(cats["payment_matched"]) == 1 and len(cats["credit_note_matched"]) == 1


def test_a_supplier_statement_from_a_sheet(client, H, tmp_path):
    a, b, c, cn, item = _books(client, H, tmp_path, 2000, "Statement Sheet Ltd")
    csv = ",".join(HEAD) + "\n" + "".join(",".join(r) + "\n" for r in _rows(a, b, cn, item))
    r = client.post(f"/api/v1/suppliers/{a['supplier_key']}/statement", headers=H, files={"file": ("statement.csv", csv.encode())})
    assert r.status_code == 201, r.text
    _check(r.json(), a, b, c)


def test_the_same_kind_of_statement_as_a_digital_pdf(client, H, tmp_path):
    a, b, c, cn, item = _books(client, H, tmp_path, 2010, "Statement Pdf Ltd")
    path = tmp_path / "statement.pdf"
    cv = canvas.Canvas(str(path), pagesize=A4)
    cols, y = [40, 120, 240, 420, 500], 780
    for row in [HEAD, *_rows(a, b, cn, item)]:
        for k, v in enumerate(row):
            if v:
                (cv.drawRightString(cols[k] + 60, y, v) if k >= 3 else cv.drawString(cols[k], y, v))
        y -= 18
    cv.save()
    r = client.post(f"/api/v1/suppliers/{a['supplier_key']}/statement", headers=H, files={"file": ("statement.pdf", path.read_bytes())})
    assert r.status_code == 201, r.text
    _check(r.json(), a, b, c)


def test_a_scanned_statement_is_refused_with_a_reason(client, H, tmp_path):
    a = _approved(client, H, tmp_path, 2020, supplier_name="Statement Scan Ltd", currency="GBP")
    path = tmp_path / "scan.pdf"
    cv = canvas.Canvas(str(path), pagesize=A4)
    cv.drawString(40, 780, "x")  # almost no text: read as a scan
    cv.save()
    r = client.post(f"/api/v1/suppliers/{a['supplier_key']}/statement", headers=H, files={"file": ("scan.pdf", path.read_bytes())})
    assert r.status_code == 422 and "scan" in r.json()["detail"]
