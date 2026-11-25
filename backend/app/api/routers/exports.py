"""Export approved and paid invoices to accounting software (CSV or Tally XML), and the audit trail."""
import csv
import io
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Correction, Document, Invoice, InvoiceApproval, PaymentEvent, PaymentItem, PaymentRun, User
from app.db.session import get_db
from app.pipeline import accounting

router = APIRouter(tags=["exports"])


@router.get("/exports/accounting")
def accounting_export(format: str = "csv", status: str = "approved", date_from: date | None = None, date_to: date | None = None,
                      db: Session = Depends(get_db)):
    """status: approved (approved and not paid), paid, or all (both)."""
    if format not in ("csv", "tally"):
        raise HTTPException(422, "format must be csv or tally.")
    if status not in ("approved", "paid", "all"):
        raise HTTPException(422, "status must be approved, paid or all.")
    q = (select(Invoice).join(Document).where(Invoice.status == "approved", (Document.role.is_(None) | (Document.role == "invoices")))
         .order_by(Invoice.invoice_date.asc().nullslast(), Invoice.created_at))
    if status == "approved":
        q = q.where(Invoice.paid_at.is_(None))
    elif status == "paid":
        q = q.where(Invoice.paid_at.is_not(None))
    if date_from:
        q = q.where(Invoice.invoice_date >= date_from)
    if date_to:
        q = q.where(Invoice.invoice_date <= date_to)
    invs = db.scalars(q).all()
    stamp = date.today().isoformat()
    if format == "csv":
        runs = {r.id: r.name for r in db.scalars(select(PaymentRun))}
        return Response(accounting.to_csv(invs, runs), media_type="text/csv",
                        headers={"Content-Disposition": f'attachment; filename="invoices-{status}-{stamp}.csv"'})
    paid = {p.invoice_id: p for p in db.scalars(select(PaymentItem).where(
        PaymentItem.invoice_id.in_([i.id for i in invs]), PaymentItem.status == "confirmed"))}
    xml, skipped = accounting.to_tally(invs, paid)
    return Response(xml, media_type="application/xml",
                    headers={"Content-Disposition": f'attachment; filename="tally-vouchers-{status}-{stamp}.xml"',
                             "X-Vouchers": str(len(invs) - len(skipped)), "X-Skipped": str(len(skipped))})


@router.get("/exports/audit.csv")
def audit_export(date_from: date | None = None, date_to: date | None = None, invoice_id: str | None = None,
                 supplier: str | None = None, person: str | None = None, db: Session = Depends(get_db)):
    """Every change, approval step, note and payment state change, oldest first, as a CSV.
    Filters: a date range, one invoice, a supplier (name contains) and a person (name contains).
    Cells that start with = + - or @ are quoted so a spreadsheet does not run them."""
    rows = []
    q = select(Correction, Invoice).join(Invoice, Invoice.id == Correction.invoice_id)
    for c, inv in db.execute(q):
        kind = {"note": "note", "status": "approval", "approval": "approval step", "payment": "payment"}.get(c.field, "change")
        rows.append((c.created_at, c.corrected_by, kind, inv, c.field, c.old_value, c.new_value, c.reason))
    for a, inv in db.execute(select(InvoiceApproval, Invoice).join(Invoice, Invoice.id == InvoiceApproval.invoice_id)):
        behalf = db.get(User, a.on_behalf_of).name if a.on_behalf_of and db.get(User, a.on_behalf_of) else None
        rows.append((a.created_at, a.user_name, "approval step", inv, f"step {a.step}", None, "given",
                     f"on behalf of {behalf}" if behalf else None))
    q = (select(PaymentEvent, Invoice).join(PaymentItem, PaymentItem.id == PaymentEvent.payment_item_id)
         .join(Invoice, Invoice.id == PaymentItem.invoice_id))
    for e, inv in db.execute(q):
        rows.append((e.created_at, e.actor_name, "payment event", inv, e.event_type, e.from_state, e.to_state, e.reason))

    def keep(r) -> bool:
        when, who, _, inv, *_ = r
        if date_from and when.date() < date_from:
            return False
        if date_to and when.date() > date_to:
            return False
        if invoice_id and str(inv.id) != invoice_id:
            return False
        if supplier and supplier.lower() not in (inv.supplier_name or "").lower():
            return False
        if person and person.lower() not in (who or "").lower():
            return False
        return True

    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["when", "who", "kind", "invoice_id", "invoice_number", "supplier", "what", "from", "to", "reason"])
    for when, who, kind, inv, what, old, new, reason in sorted(filter(keep, rows), key=lambda r: r[0]):
        w.writerow([when.isoformat(), accounting._cell(who), kind, inv.id, accounting._cell(inv.invoice_number), accounting._cell(inv.supplier_name),
                    accounting._cell(what), accounting._cell(old), accounting._cell(new), accounting._cell(reason)])
    return Response(buf.getvalue(), media_type="text/csv", headers={"Content-Disposition": 'attachment; filename="audit-trail.csv"'})
