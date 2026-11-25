"""Credit notes set against the invoice they correct.

A credit note that names its original invoice (Mushak 6.7 must) is set
against that invoice when exactly one open invoice from the same supplier,
in the same currency, carries that number. From then on the invoice's amount
due is its total less the credit, What is due and the ageing count the money
once, and the bank file pays the net. A person can set or clear it by hand."""
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select

from app.db.models import Document, Invoice
from app.pipeline.extract.normalize import norm_invoice_number
from app.pipeline.validate.rules import F

CENT = Decimal("0.01")


def is_credit(i: Invoice) -> bool:
    return i.doc_type == "credit_note" or (i.total is not None and i.total < 0)


def can_take_credit(inv: Invoice) -> bool:
    """An invoice still open: not paid, not in a bank file, not itself a note."""
    return not is_credit(inv) and inv.paid_at is None and inv.payment_batch_id is None and inv.doc_type != "debit_note"


def link(db, note: Invoice) -> list[dict]:
    """Finds the invoice a credit note corrects, sets it when it is the only one, and says what happened."""
    if not is_credit(note):
        return []
    if note.applied_to_invoice_id:
        target = db.get(Invoice, note.applied_to_invoice_id)
        name = target.invoice_number if target else "?"
        return [F("CREDIT_APPLIED", "info", "invoice_number", f"Set against invoice {name}.", actual=name)]
    if not note.related_invoice_number:
        return [F("CREDIT_UNAPPLIED", "info", None, "The credit note names no original invoice; set it against one by hand.")]
    number = norm_invoice_number(note.related_invoice_number)
    rows = db.scalars(select(Invoice).join(Document).where(
        Invoice.id != note.id, Invoice.invoice_number_norm == number, Invoice.supplier_norm == note.supplier_norm,
        Document.role.is_(None) | (Document.role == "invoices"))).all()
    open_rows = [r for r in rows if can_take_credit(r) and (not note.currency or r.currency == note.currency)]
    if len(open_rows) == 1:
        note.applied_to_invoice_id = open_rows[0].id
        return [F("CREDIT_APPLIED", "info", "invoice_number", f"Set against invoice {open_rows[0].invoice_number}.",
                  actual=open_rows[0].invoice_number)]
    if len(open_rows) > 1:
        return [F("CREDIT_UNAPPLIED", "warning", None, f"{len(open_rows)} open invoices carry number {note.related_invoice_number}; choose one.")]
    return [F("CREDIT_UNAPPLIED", "warning", None,
              f"The original invoice {note.related_invoice_number} is not open on file from this supplier.", actual=note.related_invoice_number)]


def applied(db, invoice_ids) -> dict:
    """invoice id -> the credit notes set against it, that are still open themselves."""
    ids = list(invoice_ids)
    if not ids:
        return {}
    out = defaultdict(list)
    for c in db.scalars(select(Invoice).where(Invoice.applied_to_invoice_id.in_(ids), Invoice.paid_at.is_(None))):
        out[c.applied_to_invoice_id].append(c)
    return out


def amount_due(inv: Invoice, credits: list[Invoice]) -> Decimal:
    """What is still to pay on an invoice once its credit notes are taken off."""
    total = abs(inv.total or Decimal("0"))
    return (total - sum((abs(c.total or 0) for c in credits), Decimal("0"))).quantize(CENT)
