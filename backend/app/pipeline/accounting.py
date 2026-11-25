"""Approved and paid invoices for the accounting software: a flat CSV, and
Tally XML vouchers (Tally is what most Bangladeshi offices keep their books in).

Each approved invoice becomes a Purchase voucher: the supplier's ledger is
credited with the total, the purchase ledger is debited with the total less VAT,
and the VAT ledger with the VAT, so every voucher balances to the paisa. A paid
invoice also gets a Payment voucher: the supplier is debited and the bank
credited. A credit note becomes a Debit Note with the signs turned round.
The field mapping is documented in docs/accounting-export.md."""
import csv
import io
import re
from decimal import Decimal
from xml.etree import ElementTree as ET

from app.core.config import get_settings

Q = Decimal("0.01")
CSV_COLUMNS = ["invoice_id", "supplier", "supplier_bin", "invoice_number", "invoice_date", "due_date", "currency",
               "net", "vat", "total", "status", "approved_by", "paid_on", "payment_run"]


def _amounts(inv) -> tuple[Decimal, Decimal, Decimal]:
    """(net, vat, total), all positive, rounded to the paisa or cent; net is total less VAT."""
    total = abs(inv.total or Decimal(0)).quantize(Q)
    vat = abs(inv.tax or Decimal(0)).quantize(Q)
    return total - vat, vat, total


def _cell(v) -> str:
    s = "" if v is None else str(v)
    # a leading = + - @ would run as a formula in a spreadsheet
    return "'" + s if s[:1] in ("=", "+", "-", "@", "\t", "\r") else s


def to_csv(invoices, run_names: dict | None = None) -> str:
    run_names = run_names or {}
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLUMNS)
    for inv in invoices:
        net, vat, total = _amounts(inv)
        sign = -1 if inv.doc_type == "credit_note" else 1
        w.writerow([inv.id, _cell(inv.supplier_name), inv.supplier_bin or "", _cell(inv.invoice_number),
                    inv.invoice_date or "", inv.due_date or "", inv.currency or "",
                    f"{sign * net:.2f}", f"{sign * vat:.2f}", f"{sign * total:.2f}",
                    "paid" if inv.paid_at else inv.status, _cell(inv.approved_by),
                    inv.paid_at.date().isoformat() if inv.paid_at else "", _cell(run_names.get(inv.payment_run_id, ""))])
    return buf.getvalue()


def _txt(v, n: int = 100) -> str:
    # OCR can leave control characters, which XML does not allow; Tally ledger names stop at 100
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(v or "")).strip()[:n]


def _sub(parent, tag, text=None, **attrs):
    el = ET.SubElement(parent, tag, attrs)
    if text is not None:
        el.text = text
    return el


def _entry(v, ledger: str, debit: bool, amount: Decimal):
    """Tally writes a debit as a negative amount marked ISDEEMEDPOSITIVE Yes, a credit as positive and No."""
    e = _sub(v, "ALLLEDGERENTRIES.LIST")
    _sub(e, "LEDGERNAME", _txt(ledger))
    _sub(e, "ISDEEMEDPOSITIVE", "Yes" if debit else "No")
    _sub(e, "AMOUNT", f"{-amount if debit else amount:.2f}")


def _voucher(msg, kind: str, when, number: str, party: str, narration: str):
    v = _sub(msg, "VOUCHER", VCHTYPE=kind, ACTION="Create")
    _sub(v, "DATE", when.strftime("%Y%m%d"))
    _sub(v, "VOUCHERTYPENAME", kind)
    _sub(v, "VOUCHERNUMBER", _txt(number, 50))
    _sub(v, "PARTYLEDGERNAME", party)
    _sub(v, "NARRATION", _txt(narration, 400))
    return v


def to_tally(invoices, paid: dict | None = None) -> tuple[str, list]:
    """Returns (xml, skipped). Only invoices in the company's currency are written,
    because a foreign-currency voucher needs a rate the invoice does not carry.
    paid: invoice id -> its confirmed payment, whose VDS and TDS go to their own ledgers."""
    s = get_settings()
    root = ET.Element("ENVELOPE")
    _sub(_sub(root, "HEADER"), "TALLYREQUEST", "Import Data")
    imp = _sub(_sub(root, "BODY"), "IMPORTDATA")
    desc = _sub(imp, "REQUESTDESC")
    _sub(desc, "REPORTNAME", "Vouchers")
    _sub(_sub(desc, "STATICVARIABLES"), "SVCURRENTCOMPANY", _txt(s.tally_company))
    data = _sub(imp, "REQUESTDATA")
    skipped = []
    for inv in invoices:
        if inv.currency != s.tally_currency or inv.total is None or not inv.invoice_date:
            skipped.append(inv)
            continue
        net, vat, total = _amounts(inv)
        party = _txt(inv.supplier_name or "Unknown supplier")
        ref = inv.invoice_number or str(inv.id)[:8]
        msg = _sub(data, "TALLYMESSAGE")
        credit_note = inv.doc_type == "credit_note"
        v = _voucher(msg, "Debit Note" if credit_note else "Purchase", inv.invoice_date, ref, party,
                     f"Supplier invoice {ref}" + (f", seller BIN {inv.supplier_bin}" if inv.supplier_bin else ""))
        _sub(v, "REFERENCE", _txt(ref, 50))
        # a purchase credits the supplier; a credit note from the supplier debits it
        _entry(v, party, debit=credit_note, amount=total)
        _entry(v, s.tally_purchase_ledger, debit=not credit_note, amount=net)
        if vat:
            _entry(v, s.tally_vat_ledger, debit=not credit_note, amount=vat)
        if inv.paid_at and not credit_note:
            item = (paid or {}).get(inv.id)
            vds = (item.vds or Decimal(0)).quantize(Q) if item else Decimal(0)
            tds = (item.tds or Decimal(0)).quantize(Q) if item else Decimal(0)
            bank = item.amount.quantize(Q) if item else total
            p = _voucher(_sub(data, "TALLYMESSAGE"), "Payment", inv.paid_at.date(), f"PAY-{ref}", party, f"Payment of invoice {ref}")
            # the supplier is settled by what the bank sent plus what was withheld for the government
            _entry(p, party, debit=True, amount=bank + vds + tds)
            _entry(p, s.tally_bank_ledger, debit=False, amount=bank)
            if vds:
                _entry(p, s.tally_vds_ledger, debit=False, amount=vds)
            if tds:
                _entry(p, s.tally_tds_ledger, debit=False, amount=tds)
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n", skipped
