"""Export approved and paid invoices to accounting software: CSV or Tally XML."""
from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db.models import Document, Invoice, PaymentItem, PaymentRun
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
