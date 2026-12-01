"""Reports an accountant asks for: the accounts payable ageing, and the rates
an admin types in to show it in taka."""
import csv
import io
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routers.payruns import UNPAID, _invoice_rows, duplicate_of, is_credit
from app.api.deps import Actor, get_actor, not_in_demo
from app.db.models import FxRate, Invoice
from app.db.session import get_db
from app.pipeline import accounting, fx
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
    data = age(_open_items(db), as_of)
    return {"as_of": str(as_of), "buckets": list(BUCKETS), "currencies": data, "bdt": ageing_in_bdt(data, fx.load(db), as_of)}


def ageing_in_bdt(data: dict, all_rates: list[fx.Rate], as_of: date) -> dict:
    """Each currency's bucket totals in taka with the rate used, and their sum.
    A currency without a rate is listed under missing and not added in."""
    per, missing = {}, []
    totals = {b: Decimal("0.00") for b in BUCKETS}
    for ccy, block in data.items():
        r = fx.pick(all_rates, ccy, as_of)
        if r is None:
            missing.append(ccy)
            continue
        conv = {b: fx.to_bdt(Decimal(block["totals"][b]), r) for b in BUCKETS}
        # rounding each bucket can leave a paisa over; the largest bucket takes it, so the buckets add up to the converted total
        biggest = max(BUCKETS, key=lambda b: abs(conv[b]))
        conv[biggest] += fx.to_bdt(Decimal(block["total"]), r) - sum(conv.values(), Decimal("0.00"))
        for b in BUCKETS:
            totals[b] += conv[b]
        per[ccy] = {"buckets": {b: f"{v:.2f}" for b, v in conv.items()}, "total": f"{sum(conv.values(), Decimal('0.00')):.2f}",
                    "rate": f"{r.rate.normalize():f}", "rate_date": str(r.on)}
    return {"currencies": per, "totals": {b: f"{v:.2f}" for b, v in totals.items()},
            "total": f"{sum(totals.values(), Decimal('0.00')):.2f}", "missing": missing}


class RateIn(BaseModel):
    currency: str = Field(pattern=r"^[A-Z]{3}$")
    rate_to_bdt: Decimal = Field(gt=0, max_digits=18, decimal_places=6)
    rate_date: date
    source: str | None = Field(default=None, max_length=200)


def _rate_out(r: FxRate) -> dict:
    return {"id": r.id, "currency": r.currency, "rate_to_bdt": f"{r.rate_to_bdt.normalize():f}", "rate_date": str(r.rate_date),
            "source": r.source, "set_by": r.set_by}


@router.get("/fx-rates")
def list_rates(db: Session = Depends(get_db)):
    return [_rate_out(r) for r in db.scalars(select(FxRate).order_by(FxRate.currency, FxRate.rate_date.desc()))]


@router.post("/fx-rates", status_code=201, dependencies=[Depends(not_in_demo)])
def add_rate(body: RateIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """An admin types a rate in; nothing is fetched from outside."""
    if not actor.is_admin:
        raise HTTPException(403, "Only an admin can set rates.")
    if body.currency == "BDT":
        raise HTTPException(422, "Taka needs no rate.")
    r = FxRate(**body.model_dump(), set_by=actor.name)
    db.add(r)
    db.commit()
    return _rate_out(r)


@router.delete("/fx-rates/{rate_id}", status_code=204, dependencies=[Depends(not_in_demo)])
def drop_rate(rate_id: int, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    if not actor.is_admin:
        raise HTTPException(403, "Only an admin can set rates.")
    r = db.get(FxRate, rate_id)
    if r:
        db.delete(r)
        db.commit()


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
