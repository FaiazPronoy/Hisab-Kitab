"""Credit notes set against the invoice they correct.

A credit note that names its original invoice (Mushak 6.7 must) is set
against that invoice when exactly one open invoice from the same supplier,
in the same currency, carries that number. From then on the invoice's amount
due is its total less the credit once a person has approved the credit note,
What is due and the ageing count the money once, and the bank file pays the
net. A credit note still waiting for approval holds the bank file back. A
person can set or clear it by hand until the invoice is in a bank file."""
from collections import defaultdict
from decimal import Decimal

from sqlalchemy import select

from app.db.models import Document, Invoice, ValidationResult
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


DUPLICATES = ("DUP_INVOICE", "DUP_CONFLICT", "DUP_SUSPECTED")


def _set_against(db, invoice_ids) -> list[Invoice]:
    """Open credit notes set against these invoices. A suspected copy of another credit note never counts."""
    ids = list(invoice_ids)
    if not ids:
        return []
    notes = list(db.scalars(select(Invoice).where(Invoice.applied_to_invoice_id.in_(ids), Invoice.paid_at.is_(None))
                            .order_by(Invoice.created_at, Invoice.id)))
    if not notes:
        return []
    pairs = db.execute(select(ValidationResult.invoice_id, ValidationResult.related_invoice_id).where(
        ValidationResult.invoice_id.in_([n.id for n in notes]), ValidationResult.rule_code.in_(DUPLICATES),
        ValidationResult.related_invoice_id.is_not(None))).all()
    born = {i.id: (i.created_at, str(i.id)) for i in db.scalars(select(Invoice).where(Invoice.id.in_({p[1] for p in pairs} | {p[0] for p in pairs})))}
    copies = {a for a, b in pairs if b in born and born[a] > born[b]}
    out, seen = [], set()
    for n in notes:
        key = (n.applied_to_invoice_id, n.invoice_number_norm, n.total) if n.invoice_number_norm else n.id
        if n.id in copies or key in seen:
            continue
        seen.add(key)
        out.append(n)
    return out


def applied(db, invoice_ids) -> dict:
    """invoice id -> the credit notes that lower what is paid on it: set against it, approved by a person, same currency."""
    out = defaultdict(list)
    notes = _set_against(db, invoice_ids)
    ccy = dict(db.execute(select(Invoice.id, Invoice.currency).where(Invoice.id.in_([n.applied_to_invoice_id for n in notes]))).all()) if notes else {}
    for n in notes:
        if n.status == "approved" and n.currency == ccy.get(n.applied_to_invoice_id):
            out[n.applied_to_invoice_id].append(n)
    return out


def waiting(db, invoice_ids) -> list[Invoice]:
    """Credit notes set against these invoices that nobody has approved yet."""
    return [n for n in _set_against(db, invoice_ids) if n.status != "approved"]


def used(db, note: Invoice) -> bool:
    """The credit was taken off an invoice that is in a bank file or paid, so it is spent."""
    if not is_credit(note) or note.applied_to_invoice_id is None:
        return False
    target = db.get(Invoice, note.applied_to_invoice_id)
    return target is not None and (target.paid_at is not None or target.payment_batch_id is not None)


def amount_due(inv: Invoice, credits: list[Invoice]) -> Decimal:
    """What is still to pay on an invoice once its credit notes are taken off."""
    total = abs(inv.total or Decimal("0"))
    return (total - sum((abs(c.total or 0) for c in credits), Decimal("0"))).quantize(CENT)
