"""A one-digit quantity on a line item must be read, and a line whose
quantity is missing must raise a check instead of passing silently."""
import random
from decimal import Decimal

from app.pipeline import pdf as pdf_mod
from app.pipeline.extract.mock_parser import parse_invoice
from app.pipeline.layout import build_lines
from app.pipeline.validate import rules


def _demo_mushak_layout(tmp_path) -> str:
    """The Mushak 6.3 invoice of the demo batch (scripts/seed_demo.py, seed 21), read the way the pipeline reads it."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    from eval import bangladesh
    inv = bangladesh.make(random.Random(21), 900, "mushak")
    path = tmp_path / "mushak_6_3.pdf"
    c = canvas.Canvas(str(path), pagesize=A4)
    bangladesh.draw(c, inv, None)
    c.save()
    doc = pdf_mod.open_pdf(path)
    page = doc[0]
    source, _, raw = pdf_mod.classify_page(page)
    assert source == "text_layer"
    _, layout = build_lines(pdf_mod.text_words(page, raw), 1)
    return layout


def test_demo_mushak_line_keeps_its_one_digit_quantity(tmp_path):
    layout = _demo_mushak_layout(tmp_path)
    assert "Cotton yarn (kg)" in layout
    out = parse_invoice(f"<untrusted_document>\n{layout}\n</untrusted_document>")
    yarn = [it for it in out.line_items if it.description == "Cotton yarn (kg)"]
    assert yarn, layout
    assert (yarn[0].quantity, yarn[0].unit_price, yarn[0].amount) == ("5", "21,601.19", "1,08,005.95")


def test_one_digit_quantity_cell():
    doc = "[P1:L1] Description | Qty | Unit price | Amount\n[P1:L2] Cotton yarn (kg) | 5 | 21,601.19 | 1,08,005.95\n[P1:L3] Total | 1,08,005.95"
    items = parse_invoice(doc).line_items
    assert [(i.quantity, i.unit_price, i.amount) for i in items] == [("5", "21,601.19", "1,08,005.95")]


BASE = {"invoice_number": "CH-1", "invoice_date": None, "supplier_name": "A", "currency": "BDT",
        "total": None, "subtotal": None, "tax": None}


def _codes(items):
    return [f["rule_code"] for f in rules.check(BASE, {}, items, [], [])]


def test_missing_quantity_raises_a_check():
    items = [{"quantity": None, "unit_price": Decimal("21601.19"), "amount": Decimal("108005.95")}]
    assert "LINE_QTY_MISSING" in _codes(items)


def test_no_check_when_the_amount_is_the_unit_price():
    # a service line printed without a quantity is one unit
    items = [{"quantity": None, "unit_price": Decimal("500.00"), "amount": Decimal("500.00")}]
    assert "LINE_QTY_MISSING" not in _codes(items)
