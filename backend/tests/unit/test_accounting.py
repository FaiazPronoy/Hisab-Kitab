"""Accounting export: CSV and Tally vouchers that balance."""
import uuid
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from xml.etree import ElementTree as ET

from app.pipeline import accounting


def inv(**over):
    base = dict(id=uuid.uuid4(), supplier_name="Padma Packaging Ltd", supplier_bin="0009679290810", invoice_number="CH-2026-58635",
                invoice_date=date(2026, 2, 18), due_date=date(2026, 3, 20), currency="BDT", total=Decimal("115000.0000"),
                tax=Decimal("15000.0000"), status="approved", approved_by="Farhan Hossain", paid_at=None,
                payment_run_id=None, doc_type="invoice")
    base.update(over)
    return SimpleNamespace(**base)


def entries(v):
    return [(e.findtext("LEDGERNAME"), e.findtext("ISDEEMEDPOSITIVE"), Decimal(e.findtext("AMOUNT")))
            for e in v.findall("ALLLEDGERENTRIES.LIST")]


def test_purchase_voucher_balances_and_names_the_ledgers():
    xml, skipped = accounting.to_tally([inv()])
    assert not skipped
    root = ET.fromstring(xml)
    assert root.findtext("HEADER/TALLYREQUEST") == "Import Data"
    v = root.find(".//VOUCHER")
    assert v.get("VCHTYPE") == "Purchase" and v.findtext("DATE") == "20260218" and v.findtext("REFERENCE") == "CH-2026-58635"
    got = entries(v)
    assert got == [("Padma Packaging Ltd", "No", Decimal("115000.00")), ("Purchase Accounts", "Yes", Decimal("-100000.00")),
                   ("Input VAT", "Yes", Decimal("-15000.00"))]
    assert sum(a for _, _, a in got) == 0
    assert "0009679290810" in v.findtext("NARRATION")


def test_a_paid_invoice_also_gets_a_payment_voucher():
    xml, _ = accounting.to_tally([inv(paid_at=datetime(2026, 3, 1, 10, tzinfo=timezone.utc))])
    vs = ET.fromstring(xml).findall(".//VOUCHER")
    assert [v.get("VCHTYPE") for v in vs] == ["Purchase", "Payment"]
    pay = entries(vs[1])
    assert pay == [("Padma Packaging Ltd", "Yes", Decimal("-115000.00")), ("Bank Account", "No", Decimal("115000.00"))]


def test_credit_note_turns_the_signs_round_and_foreign_currency_is_skipped():
    xml, skipped = accounting.to_tally([inv(doc_type="credit_note", total=Decimal("-1150.00"), tax=Decimal("-150.00")),
                                        inv(currency="EUR")])
    vs = ET.fromstring(xml).findall(".//VOUCHER")
    assert len(vs) == 1 and vs[0].get("VCHTYPE") == "Debit Note"
    assert entries(vs[0])[0] == ("Padma Packaging Ltd", "Yes", Decimal("-1150.00"))
    assert len(skipped) == 1 and skipped[0].currency == "EUR"


def test_csv_has_net_vat_total_and_blocks_formulas():
    out = accounting.to_csv([inv(supplier_name="=HYPERLINK(1)")]).splitlines()
    assert out[0].split(",") == accounting.CSV_COLUMNS
    row = out[1].split(",")
    assert row[1] == "'=HYPERLINK(1)" and row[7:10] == ["100000.00", "15000.00", "115000.00"] and row[10] == "approved"
