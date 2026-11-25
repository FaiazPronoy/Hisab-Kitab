"""Three-way match through the API: PO lines and goods received notes from a
spreadsheet or typed in, and the invoice checked against both."""
from decimal import Decimal

import pytest

from tests.integration.test_product import invoice, pdf, up

pytestmark = pytest.mark.usefixtures("db_ready")


def codes(inv):
    return {f["rule_code"] for f in inv["findings_list"]}


def send(client, H, kind, name, text):
    return client.post("/api/v1/procurement/upload", headers=H, data={"kind": kind}, files={"file": (name, text.encode())})


def test_price_above_the_po_and_more_billed_than_received_are_caught(client, H, tmp_path):
    # the first seed from 1500 whose generated invoice has at least two lines
    seed = next(s for s in range(1500, 1510)
                if len(pdf(tmp_path, s, supplier_name="Three Way Supplies Ltd", po_number="PO-3W-1500", currency="GBP")[1]["line_items"]) >= 2)
    p, _ = pdf(tmp_path, seed, supplier_name="Three Way Supplies Ltd", po_number="PO-3W-1500", currency="GBP")
    inv = invoice(client, H, up(client, H, p)["document_id"])
    lines = [li for li in inv["line_items"] if li["quantity"] and li["unit_price"]]
    assert len(lines) >= 2, "the generated invoice needs two priced lines"
    first, second = lines[0], lines[1]
    # the PO agreed a lower price for the first item; the warehouse received one less of the second
    cheaper = Decimal(first["unit_price"]) - Decimal("1.00")
    po_csv = ("PO Number,Item,Qty,Unit Price,Currency\n"
              f"PO-3W-1500,\"{first['description']}\",{first['quantity']},{cheaper},GBP\n"
              f"PO-3W-1500,\"{second['description']}\",{second['quantity']},{second['unit_price']},GBP\n")
    r = send(client, H, "po_lines", "po-lines.csv", po_csv)
    assert r.status_code == 201 and r.json()["invoices_checked_again"] >= 1
    after_po = invoice(client, H, inv["document_id"])
    assert {"PO_PRICE", "GRN_MISSING"} <= codes(after_po)

    short = Decimal(second["quantity"]) - 1
    grn_csv = ("GRN No,PO Number,Item,Qty Received,Date\n"
               f"GRN-77,PO-3W-1500,\"{first['description']}\",{first['quantity']},2026-03-01\n"
               f"GRN-77,PO-3W-1500,\"{second['description']}\",{short},2026-03-01\n")
    assert send(client, H, "grns", "grn.csv", grn_csv).status_code == 201
    after_grn = invoice(client, H, inv["document_id"])
    found = {f["rule_code"]: f for f in after_grn["findings_list"]}
    assert "GRN_MISSING" not in found and "GRN_SHORT" in found and "PO_PRICE" in found
    assert Decimal(found["GRN_SHORT"]["expected"]) == short
    assert after_grn["status"] == "needs_review"

    side = client.get(f"/api/v1/invoices/{inv['id']}/three-way", headers=H).json()
    assert side["available"] and side["receipts"][0]["grn_number"] == "GRN-77"
    assert any(r["po"] and Decimal(r["po"]["unit_price"]) == cheaper for r in side["rows"])
    # the same receipt uploaded again adds nothing
    send(client, H, "grns", "grn.csv", grn_csv)
    assert len([g for g in client.get("/api/v1/goods-receipts", headers=H).json() if g["po_number"] == "PO-3W-1500"]) == 1


def test_a_receipt_typed_in_clears_grn_missing(client, H, tmp_path):
    p, _ = pdf(tmp_path, 1520, supplier_name="Typed Receipt Ltd", po_number="PO-3W-1510", currency="GBP")
    inv = invoice(client, H, up(client, H, p)["document_id"])
    lines = [li for li in inv["line_items"] if li["quantity"]]
    po_csv = "PO Number,Item,Qty,Unit Price\n" + "".join(
        f"PO-3W-1510,\"{li['description']}\",{li['quantity']},{li['unit_price'] or 0}\n" for li in lines)
    send(client, H, "po_lines", "po.csv", po_csv)
    assert "GRN_MISSING" in codes(invoice(client, H, inv["document_id"]))
    body = {"grn_number": "GRN-TYPED-1", "po_number": "PO-3W-1510", "received_on": "2026-03-02",
            "lines": [{"description": li["description"], "quantity": li["quantity"]} for li in lines]}
    r = client.post("/api/v1/goods-receipts", headers=H, json=body)
    assert r.status_code == 201
    assert not {"GRN_MISSING", "GRN_SHORT"} & codes(invoice(client, H, inv["document_id"]))
    assert client.post("/api/v1/goods-receipts", headers=H, json=body).status_code == 409


def test_a_spreadsheet_without_the_needed_columns_is_refused(client, H):
    r = send(client, H, "grns", "bad.csv", "foo,bar\n1,2\n")
    assert r.status_code == 422 and "header" in r.json()["detail"]
