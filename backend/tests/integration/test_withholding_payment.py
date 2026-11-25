"""A taka payment with VDS and TDS: the bank file pays the net, the run shows
gross, VDS, TDS and net, and Tally posts the withheld amounts to their ledgers."""
import random
from decimal import Decimal
from xml.etree import ElementTree as ET

import pytest

from app.db.session import SessionLocal
from app.pipeline import payment_state
from eval import generator
from tests.integration.test_product import _approved

pytestmark = pytest.mark.usefixtures("db_ready")
NS = {"p": "urn:iso:std:iso:20022:tech:xsd:pain.001.001.09"}


def test_vds_and_tds_are_withheld_and_posted(client, H, tmp_path):
    rng = random.Random(1700)
    inv = _approved(client, H, tmp_path, 1700, supplier_name="Withholding Consult Ltd", currency="BDT", iban=generator.iban(rng))
    key = inv["supplier_key"]
    r = client.put(f"/api/v1/suppliers/{key}/withholding", headers=H,
                   json={"vds_code": "S032_consultancy", "tds_code": "consultancy_company", "has_psr": True})
    assert r.status_code == 200 and r.json()["vds_code"] == "S032_consultancy"
    assert client.put(f"/api/v1/suppliers/{key}/withholding", headers=H, json={"vds_code": "made_up"}).status_code == 422

    total, tax = Decimal(inv["total"]), Decimal(inv["tax"] or "0")
    base = total - tax
    vds = (base * Decimal("0.15")).quantize(Decimal("0.01"))
    tds = (base * Decimal("0.075")).quantize(Decimal("0.01"))
    net = total - vds - tds

    run = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2026-12-15", "invoice_ids": [inv["id"]]}).json()
    made = client.post(f"/api/v1/payment-runs/{run['id']}/file", headers=H, json={"format": "pain001"}).json()
    xml = ET.fromstring(client.get(f"/api/v1/payments/batches/{made['file']['id']}/file", headers=H).text)
    assert Decimal(xml.find(".//p:CdtTrfTxInf/p:Amt/p:InstdAmt", NS).text) == net
    detail = client.get(f"/api/v1/payment-runs/{run['id']}", headers=H).json()
    item = detail["items"][0]
    assert (Decimal(item["gross"]), Decimal(item["vds"]), Decimal(item["tds"]), Decimal(item["amount"])) == (total, vds, tds, net)
    row = detail["by_supplier"][0]
    assert (Decimal(row["gross"]), Decimal(row["vds"]), Decimal(row["tds"]), Decimal(row["net"])) == (total, vds, tds, net)

    client.post(f"/api/v1/payment-runs/{run['id']}/sent", headers=H)
    with SessionLocal() as db:
        payment_state.move(db, item["id"], "confirmed", "Bank statement", None, "bank_statement", "test")
        db.commit()
    tally = ET.fromstring(client.get("/api/v1/exports/accounting?format=tally&status=all", headers=H).text)
    voucher = next(v for v in tally.iter("VOUCHER") if v.get("VCHTYPE") == "Payment" and v.findtext("VOUCHERNUMBER") == f"PAY-{inv['invoice_number']}")
    entries = {e.findtext("LEDGERNAME"): Decimal(e.findtext("AMOUNT")) for e in voucher.iter("ALLLEDGERENTRIES.LIST")}
    assert entries["VAT Deducted at Source"] == vds and entries["TDS Payable"] == tds and entries["Bank Account"] == net
    assert sum(entries.values()) == 0  # debit negative, credits positive: the voucher balances

    cert = client.get(f"/api/v1/payment-items/{item['id']}/vds-certificate", headers=H).json()
    assert cert["vat_deducted"] == f"{vds:.2f}" and cert["invoice_number"] == inv["invoice_number"]


def test_a_foreign_currency_payment_is_not_withheld(client, H, tmp_path):
    rng = random.Random(1710)
    inv = _approved(client, H, tmp_path, 1710, supplier_name="Withholding Euro GmbH", currency="EUR", iban=generator.iban(rng))
    client.put(f"/api/v1/suppliers/{inv['supplier_key']}/withholding", headers=H, json={"vds_code": "S032_consultancy", "tds_code": "other_service"})
    run = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2026-12-16", "invoice_ids": [inv["id"]]}).json()
    client.post(f"/api/v1/payment-runs/{run['id']}/file", headers=H, json={"format": "pain001"})
    item = client.get(f"/api/v1/payment-runs/{run['id']}", headers=H).json()["items"][0]
    assert item["vds"] is None and Decimal(item["amount"]) == Decimal(inv["total"])
