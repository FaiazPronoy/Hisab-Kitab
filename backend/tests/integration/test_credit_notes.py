"""A credit note set against the invoice it names: What is due shows the
net, the bank pays the net, and the ageing counts the money once."""
import random
from decimal import Decimal
from xml.etree import ElementTree as ET

import pytest

from app.db.session import SessionLocal
from app.pipeline import payment_state
from eval import generator
from tests.integration.test_product import _approved, invoice, pdf, up

pytestmark = pytest.mark.usefixtures("db_ready")
NS = {"p": "urn:iso:std:iso:20022:tech:xsd:pain.001.001.09"}


def rows(r):
    return {i["id"]: i for g in ("overdue", "this_week", "later", "no_due_date", "credits", "awaiting_bank") for i in r[g]["invoices"]}


def test_a_credit_note_names_its_invoice_and_the_bank_pays_the_net(client, H, tmp_path):
    rng = random.Random(1600)
    bill = _approved(client, H, tmp_path, 1600, supplier_name="Credit Link Ltd", currency="EUR", iban=generator.iban(rng), due_date="2026-12-20")
    p, _ = pdf(tmp_path, 1601, layout="credit_note", supplier_name="Credit Link Ltd", currency="EUR", original_invoice=bill["invoice_number"])
    note = invoice(client, H, up(client, H, p)["document_id"])
    assert note["doc_type"] == "credit_note"
    assert note["related_invoice_number"] == bill["invoice_number"] and note["related_evidence"]["line_id"]
    assert note["applied_to_invoice_id"] == bill["id"]
    assert "CREDIT_APPLIED" in {f["rule_code"] for f in note["findings_list"]}

    # nothing is taken off, and the bank file waits, until a person has approved the credit note
    before = rows(client.get("/api/v1/payables?today=2026-12-01", headers=H).json())[bill["id"]]
    assert before["amount_due"] is None
    held = client.post("/api/v1/payments/batches", headers=H, json={"invoice_ids": [bill["id"]]})
    assert held.status_code == 422 and "credit note" in held.json()["detail"]
    assert client.post(f"/api/v1/invoices/{note['id']}/approve", headers=H, json={}).status_code == 200

    net = Decimal(bill["total"]) - abs(Decimal(note["total"]))
    due = client.get("/api/v1/payables?today=2026-12-01", headers=H).json()
    row = rows(due)[bill["id"]]
    assert Decimal(row["amount_due"]) == net and row["credits_applied"][0]["id"] == note["id"]

    run = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2099-12-15", "invoice_ids": [bill["id"]]}).json()
    made = client.post(f"/api/v1/payment-runs/{run['id']}/file", headers=H, json={"format": "pain001"}).json()
    xml = ET.fromstring(client.get(f"/api/v1/payments/batches/{made['file']['id']}/file", headers=H).text)
    assert Decimal(xml.find(".//p:CdtTrfTxInf/p:Amt/p:InstdAmt", NS).text) == net
    item = client.get(f"/api/v1/payment-runs/{run['id']}", headers=H).json()["items"][0]
    assert Decimal(item["amount"]) == net

    # in a bank file the credit is spent: it can be neither moved nor changed
    assert client.post(f"/api/v1/invoices/{note['id']}/credit-target", headers=H, json={"invoice_id": None}).status_code == 409
    fresh = client.get(f"/api/v1/invoices/{note['id']}", headers=H).json()
    assert client.patch(f"/api/v1/invoices/{note['id']}", headers=H, json={
        "version": fresh["version"], "corrections": [{"field": "total", "value": "1"}]}).status_code == 409

    # once the invoice is paid, its credit is used up and leaves the ageing
    client.post(f"/api/v1/payment-runs/{run['id']}/sent", headers=H)
    with SessionLocal() as db:
        payment_state.move(db, item["id"], "confirmed", "Bank statement", None, "bank_statement", "test")
        db.commit()
    eur = client.get("/api/v1/reports/ageing?as_of=2026-12-01", headers=H).json()["currencies"].get("EUR", {"suppliers": []})
    assert not any(r["supplier"] == "Credit Link Ltd" for r in eur["suppliers"])


def test_a_credit_note_is_set_or_cleared_by_hand(client, H, tmp_path):
    a = _approved(client, H, tmp_path, 1610, supplier_name="Hand Credit Ltd", currency="GBP")
    other = _approved(client, H, tmp_path, 1611, supplier_name="Somebody Else Ltd", currency="GBP")
    p, _ = pdf(tmp_path, 1612, layout="credit_note", supplier_name="Hand Credit Ltd", currency="GBP")
    note = invoice(client, H, up(client, H, p)["document_id"])
    assert note["applied_to_invoice_id"] is None
    assert "CREDIT_UNAPPLIED" in {f["rule_code"] for f in note["findings_list"]}
    assert client.post(f"/api/v1/invoices/{note['id']}/credit-target", headers=H, json={"invoice_id": other["id"]}).status_code == 422
    assert client.post(f"/api/v1/invoices/{a['id']}/credit-target", headers=H, json={"invoice_id": other["id"]}).status_code == 422
    ok = client.post(f"/api/v1/invoices/{note['id']}/credit-target", headers=H, json={"invoice_id": a["id"]})
    assert ok.status_code == 200 and ok.json()["applied_to_invoice_id"] == a["id"]
    cleared = client.post(f"/api/v1/invoices/{note['id']}/credit-target", headers=H, json={"invoice_id": None}).json()
    assert cleared["applied_to_invoice_id"] is None
