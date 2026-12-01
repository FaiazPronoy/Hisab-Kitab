import uuid
from collections import defaultdict
from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Actor, get_actor
from app.api.serialize import inv_summary
from app.db.models import Correction, Document, Invoice, PaymentBatch, PaymentItem, SupplierWithholding
from app.db.session import get_db
from app.pipeline import credit, payment_state, withholding
from app.pipeline import payments as pay
from app.pipeline.extract.bank import iban_ok, mask

router = APIRouter(tags=["payments"])


@router.get("/payments/ready")
def ready(db: Session = Depends(get_db)):
    """Approved invoices that are not in a payment file yet, earliest due first."""
    rows = db.scalars(select(Invoice).join(Document).where(
        Invoice.status == "approved", Invoice.payment_batch_id.is_(None), (Document.role.is_(None) | (Document.role == "invoices")))
        .order_by(Invoice.due_date.asc().nullslast(), Invoice.created_at)).all()
    return [{**inv_summary(i), "due_date": i.due_date.isoformat() if i.due_date else None,
             "account": mask(i.bank_account), "iban": bool(i.bank_account and iban_ok(i.bank_account)),
             "approved_by": i.approved_by} for i in rows]


class BatchIn(BaseModel):
    invoice_ids: list[uuid.UUID]
    format: str = "pain001"
    execution_date: date | None = None


def _out(b: PaymentBatch) -> dict:
    return {"id": str(b.id), "format": b.format, "invoice_count": b.invoice_count, "totals": b.totals,
            "filename": b.filename, "created_by": b.created_by, "created_at": b.created_at.isoformat()}


def build_batch(db, invs: list[Invoice], fmt: str, when: date, actor: Actor, run_id=None) -> PaymentBatch:
    """Checks the invoices, makes one payment item per invoice, writes the bank
    file with each item's EndToEndId and links each invoice to it.
    The caller holds the row locks and commits."""
    bad = [i.invoice_number or str(i.id)[:8] for i in invs if i.status != "approved" or i.payment_batch_id or i.paid_at]
    if bad:
        raise HTTPException(409, f"Not approved or already paid: {', '.join(bad)}.")
    planned = [i.invoice_number or str(i.id)[:8] for i in invs if i.payment_run_id and i.payment_run_id != run_id]
    if planned:
        raise HTTPException(409, f"Already planned in a payment run: {', '.join(planned)}.")
    if when < date.today():
        raise HTTPException(422, f"The payment date {when.isoformat()} has passed. Choose today or a later day.")
    held = credit.waiting(db, [i.id for i in invs])
    if held:
        raise HTTPException(422, "A credit note is waiting for approval: " + ", ".join(n.invoice_number or str(n.id)[:8] for n in held)
                            + ". Approve it or clear it from its invoice first.")
    credits_on = credit.applied(db, [i.id for i in invs])
    due = {i.id: credit.amount_due(i, credits_on[i.id]) for i in invs if credits_on.get(i.id)}
    withheld = {}
    settings = {w.supplier_norm: w for w in db.scalars(select(SupplierWithholding).where(
        SupplierWithholding.supplier_norm.in_([i.supplier_norm for i in invs if i.supplier_norm])))}
    for i in invs:
        w = settings.get(i.supplier_norm)
        if w and withholding.applies(i.currency) and (w.vds_code not in (None, "none") or w.tds_code not in (None, "none")):
            withheld[i.id] = withholding.compute(due.get(i.id, abs(i.total)), i.total, i.tax, w.vds_code, w.tds_code, w.has_psr)
            due[i.id] = withheld[i.id].net  # the bank pays what is left after VDS and TDS
    issues = pay.problems(invs, fmt, due)
    if issues:
        raise HTTPException(422, "; ".join(issues))
    batch_id = uuid.uuid4()
    items = []
    for i in invs:
        item_id = uuid.uuid4()
        items.append(PaymentItem(id=item_id, batch_id=batch_id, run_id=run_id, invoice_id=i.id,
                                 end_to_end_id=payment_state.end_to_end_id(item_id),
                                 amount=due.get(i.id, abs(i.total)).quantize(Decimal("0.01")), currency=i.currency,
                                 creditor_name=(i.supplier_name or "")[:140] or None, creditor_account=i.bank_account,
                                 status="file_created", source="bank_file", created_by=actor.name, created_by_id=actor.user_id,
                                 gross=withheld[i.id].gross if i.id in withheld else None,
                                 vds=withheld[i.id].vds if i.id in withheld else None,
                                 tds=withheld[i.id].tds if i.id in withheld else None))
    refs = {it.invoice_id: it.end_to_end_id for it in items}
    content = pay.pain001(invs, batch_id, when, refs, due) if fmt == "pain001" else pay.to_csv(invs, refs, due)
    sums = defaultdict(Decimal)
    for it in items:
        sums[it.currency] += it.amount
    totals = {c: f"{v:.2f}" for c, v in sums.items()}
    ext = "xml" if fmt == "pain001" else "csv"
    b = PaymentBatch(id=batch_id, created_by=actor.name, format=fmt, invoice_count=len(invs),
                     totals=totals, filename=f"payments-{when.isoformat()}-{batch_id.hex[:6]}.{ext}", content=content)
    db.add(b)
    db.flush()
    for i in invs:
        i.payment_batch_id = batch_id
        db.add(Correction(invoice_id=i.id, field="payment", new_value=b.filename, reason="payment file",
                          corrected_by=actor.name, corrected_by_id=actor.user_id))
    db.add_all(items)
    db.flush()
    for it in items:
        payment_state.append_event(db, it, "payment_file_created", None, "file_created", actor.name, actor.user_id,
                                   "bank_file", payload={"file": b.filename, "format": fmt})
    return b


@router.post("/payments/batches", status_code=201)
def create_batch(body: BatchIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    if actor.role != "approver":
        raise HTTPException(403, "Only an approver can create a payment file.")
    if body.format not in ("pain001", "csv"):
        raise HTTPException(422, "format must be pain001 or csv.")
    ids = list(dict.fromkeys(body.invoice_ids))
    if not ids:
        raise HTTPException(422, "Choose at least one invoice.")
    # lock the rows so two people cannot put the same invoice in two files
    invs = db.scalars(select(Invoice).where(Invoice.id.in_(ids)).order_by(Invoice.id).with_for_update()).all()
    if len(invs) != len(ids):
        raise HTTPException(404, "Some invoices were not found.")
    b = build_batch(db, invs, body.format, body.execution_date or date.today(), actor)
    db.commit()
    return _out(b)


@router.get("/payments/batches")
def batches(db: Session = Depends(get_db)):
    rows = db.scalars(select(PaymentBatch).order_by(PaymentBatch.created_at.desc()).limit(50)).all()
    return [_out(b) for b in rows]


@router.get("/payments/batches/{batch_id}/file")
def batch_file(batch_id: uuid.UUID, db: Session = Depends(get_db)):
    b = db.get(PaymentBatch, batch_id)
    if not b:
        raise HTTPException(404, "Payment file not found.")
    media = "application/xml" if b.format == "pain001" else "text/csv"
    return Response(b.content, media_type=media, headers={"Content-Disposition": f'attachment; filename="{b.filename}"'})
