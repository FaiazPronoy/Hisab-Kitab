"""Reports an accountant asks for: the accounts payable ageing."""
import csv
import io
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routers.payruns import UNPAID, _invoice_rows, duplicate_of, is_credit
from app.db.models import Invoice
from app.db.session import get_db
from app.pipeline import accounting
from app.pipeline.ageing import BUCKETS, Open, age

router = APIRouter(tags=["reports"])
HEADINGS = {"current": "Current", "1_30": "1 to 30", "31_60": "31 to 60", "61_90": "61 to 90", "over_90": "Over 90"}


def _open_items(db) -> list[Open]:
    """The same unpaid invoices What is due lists, each counted once: a likely
    copy is left out, a credit note counts negative."""
    invs = db.scalars(_invoice_rows(db).where(Invoice.status.in_(UNPAID))).all()
    dups = duplicate_of(db, invs)
    targets = {i.applied_to_invoice_id for i in invs if i.applied_to_invoice_id}
    paid_targets = set(db.scalars(select(Invoice.id).where(Invoice.id.in_(targets), Invoice.paid_at.is_not(None)))) if targets else set()
    out = []
    for i in invs:
        if i.id in dups or i.total is None or not i.currency:
            continue
        if i.applied_to_invoice_id in paid_targets:
            continue  # this credit was used up when the invoice it was set against was paid
        amount = -abs(i.total) if is_credit(i) else i.total
        out.append(Open(i.supplier_name or "Unknown supplier", i.currency, Decimal(amount).quantize(Decimal("0.01")),
                        i.due_date or i.terms_due_date, i.invoice_date))
    return out


@router.get("/reports/ageing")
def ageing(as_of: date | None = None, db: Session = Depends(get_db)):
    as_of = as_of or date.today()
    return {"as_of": str(as_of), "buckets": list(BUCKETS), "currencies": age(_open_items(db), as_of)}


@router.get("/reports/ageing.csv")
def ageing_csv(as_of: date | None = None, db: Session = Depends(get_db)):
    """One row per supplier and currency, then a total row per currency."""
    as_of = as_of or date.today()
    data = age(_open_items(db), as_of)
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(["currency", "supplier", *[HEADINGS[b] for b in BUCKETS], "total", "invoices without a due date"])
    for ccy, block in data.items():
        for r in block["suppliers"]:
            w.writerow([ccy, accounting._cell(r["supplier"]), *[r["buckets"][b] for b in BUCKETS], r["total"], r["no_due_date"]])
        w.writerow([ccy, "Total", *[block["totals"][b] for b in BUCKETS], block["total"], ""])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="ap-ageing-{as_of}.csv"'})
