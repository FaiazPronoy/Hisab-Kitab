"""What is due, and payment runs.

/payables groups every unpaid invoice by when it is due. A payment run gathers
approved invoices for one planned date; an approver makes its bank file with
the same pain.001 or CSV code as /payments/batches and marks it sent. Only the
bank's own statement, or an approver with a written reason, makes it paid."""
import uuid
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Actor, get_actor
from app.api.routers.payments import build_batch
from app.api.serialize import SUMMARY, inv_summary
from app.db.models import Correction, Document, Invoice, PaymentItem, PaymentRun, ValidationResult
from app.pipeline import credit, fx, payment_state
from app.pipeline.extract import terms
from app.db.session import get_db

router = APIRouter(tags=["payment runs"])
UNPAID = ("approved", "auto_validated", "needs_review")
ROWS_SHOWN = 500
GROUPS = ("overdue", "this_week", "later", "no_due_date")
DUPLICATE_RULES = ("DUP_INVOICE", "DUP_CONFLICT", "DUP_SUSPECTED")


# what a count or a sum needs, read as plain rows
OPEN = (Invoice.id, Invoice.status, Invoice.doc_type, Invoice.invoice_number, Invoice.invoice_number_norm, Invoice.supplier_name,
        Invoice.supplier_norm, Invoice.currency, Invoice.total, Invoice.invoice_date, Invoice.due_date, Invoice.terms_due_date,
        Invoice.applied_to_invoice_id, Invoice.created_at)


def open_rows(db):
    """The unpaid invoices What is due lists, without loading whole invoices."""
    return db.execute(select(*OPEN).join(Document, Document.id == Invoice.document_id).where(
        Document.role.is_(None) | (Document.role == "invoices"), Invoice.paid_at.is_(None), Invoice.status.in_(UNPAID))).all()


def overdue_count(db, today: date) -> int:
    """The same number the Overdue group of What is due shows: no copies, no credit notes, nothing already at the bank."""
    rows = open_rows(db)
    late = [i for i in rows if not is_credit(i) and group_for(i.due_date or i.terms_due_date, today) == "overdue"]
    if not late:
        return 0
    skip = set(duplicate_of(db, rows)) | set(awaiting_bank(db, late))
    return sum(i.id not in skip for i in late)


def _invoice_rows(db):
    return (select(Invoice).join(Document).options(*SUMMARY)
            .where((Document.role.is_(None) | (Document.role == "invoices")), Invoice.paid_at.is_(None)))


def is_credit(i: Invoice) -> bool:
    """A credit note lowers what is owed to its supplier; it is never a payable."""
    return i.doc_type == "credit_note" or (i.total is not None and i.total < 0)


def _totals(invs, due: dict | None = None) -> dict[str, str]:
    """Signed sums per currency: a credit note counts as a negative amount, and an
    invoice with credit notes set against it counts what is still due on it."""
    sums: dict[str, Decimal] = defaultdict(Decimal)
    for i in invs:
        if i.total is not None and i.currency:
            sums[i.currency] += -abs(i.total) if is_credit(i) else (due or {}).get(i.id, i.total)
    return {c: f"{v:.2f}" for c, v in sorted(sums.items())}


def duplicate_of(db, invs) -> dict:
    """invoice id -> the earlier invoice it looks like a copy of, from the duplicate checks.

    Both invoices of a pair can carry the finding, so only the one that arrived
    later is the copy; the first one stays counted."""
    ids = {i.id for i in invs}
    if not ids:
        return {}
    rows = db.execute(select(ValidationResult.invoice_id, ValidationResult.related_invoice_id, ValidationResult.rule_code,
                             ValidationResult.expected)
                      .where(ValidationResult.rule_code.in_(DUPLICATE_RULES), ValidationResult.related_invoice_id.is_not(None))).all()
    rows = [r for r in rows if r[0] in ids]
    pair_ids = {r[0] for r in rows} | {r[1] for r in rows}
    arrived = dict(db.execute(select(Invoice.id, Invoice.created_at).where(Invoice.id.in_(pair_ids))).all())
    out = {}
    for inv_id, other_id, code, number in rows:
        if other_id not in arrived:
            continue
        if (arrived[inv_id], str(inv_id)) > (arrived[other_id], str(other_id)):
            out.setdefault(inv_id, {"id": str(other_id), "invoice_number": number, "rule_code": code})
    # the duplicate checks compare a register row only with other rows, so the same
    # invoice read once from a PDF and once from a spreadsheet is caught here
    first_seen = {}
    for i in sorted(invs, key=lambda x: (x.created_at, str(x.id))):
        key = (i.supplier_norm, i.invoice_number_norm, i.currency, i.total)
        if not (i.supplier_norm and i.invoice_number_norm and i.total is not None):
            continue
        if key in first_seen and i.id not in out:
            out[i.id] = {"id": str(first_seen[key].id), "invoice_number": i.invoice_number, "rule_code": "SAME_INVOICE"}
        first_seen.setdefault(key, i)
    return out


def awaiting_bank(db, invs) -> dict:
    """invoice id -> its payment that was sent to the bank but not yet confirmed.
    Such an invoice sits in its own group and cannot be planned again."""
    ids = [i.id for i in invs]
    if not ids:
        return {}
    rows = db.scalars(select(PaymentItem).where(PaymentItem.invoice_id.in_(ids), PaymentItem.status.in_(("sent", "exception"))))
    return {p.invoice_id: {"id": str(p.id), "status": p.status, "end_to_end_id": p.end_to_end_id,
                           "sent_at": p.sent_at.isoformat() if p.sent_at else None} for p in rows}


def group_for(due: date | None, today: date) -> str:
    if due is None:
        return "no_due_date"
    if due < today:
        return "overdue"
    if due <= today + timedelta(days=7):
        return "this_week"
    return "later"


@router.get("/payables")
def payables(today: date | None = None, db: Session = Depends(get_db)):
    """Unpaid invoices that are approved, passed their checks or wait for review,
    grouped as overdue, due within seven days, later, or with no due date.
    Open credit notes are listed apart under credits. A suspected duplicate
    is listed with the invoice it resembles and left out of every total, so
    the same money is never counted twice."""
    today = today or date.today()
    invs = sorted(open_rows(db), key=lambda i: (i.due_date is None, i.due_date or today, i.created_at))
    runs = {r.id: r for r in db.scalars(select(PaymentRun).where(PaymentRun.status.not_in(("confirmed", "cancelled"))))}
    dups = duplicate_of(db, invs)
    at_bank = awaiting_bank(db, invs)
    credits_on = credit.applied(db, [i.id for i in invs])
    due = {i.id: credit.amount_due(i, credits_on[i.id]) for i in invs if credits_on.get(i.id)}
    taken_off = {c.id for notes in credits_on.values() for c in notes}
    out = {g: {"invoices": [], "totals": {}, "count": 0} for g in (*GROUPS, "credits", "awaiting_bank")}
    counted = defaultdict(list)
    groups = defaultdict(list)
    for i in invs:
        due_on = i.due_date or i.terms_due_date
        groups["credits" if is_credit(i) else "awaiting_bank" if i.id in at_bank else group_for(due_on, today)].append(i)
    # totals and counts cover everything; only the first rows of a very long group are loaded whole and listed
    wanted = [i.id for g in groups.values() for i in g[:ROWS_SHOWN]]
    full = {i.id: i for i in db.scalars(select(Invoice).options(*SUMMARY).where(Invoice.id.in_(wanted)))}
    for g, i in ((g, i) for g, rows in groups.items() for i in rows):
        due_on = i.due_date or i.terms_due_date  # printed, or worked out from the printed terms
        dup = dups.get(i.id)
        # a credit note set against an open invoice is counted through that invoice's amount due
        if not dup and i.id not in taken_off:
            counted[g].append(i)
        out[g]["count"] += not dup
        i = full.get(i.id)
        if i is None:
            continue
        run = runs.get(i.payment_run_id)
        out[g]["invoices"].append({**inv_summary(i), "due_date": str(due_on) if due_on else None,
                                   "days": (due_on - today).days if due_on else None,
                                   "due_from_terms": i.due_date is None and i.terms_due_date is not None,
                                   "discount": terms.discount(i.invoice_date, i.total, i.payment_terms, today) if not is_credit(i) else None,
                                   "run": {"id": str(run.id), "name": run.name} if run else None,
                                   "duplicate_of": dup, "credit": g == "credits", "payment": at_bank.get(i.id),
                                   "amount_due": f"{due[i.id]:.2f}" if i.id in due else None,
                                   "credits_applied": [{"id": str(c.id), "invoice_number": c.invoice_number, "total": f"{abs(c.total or 0):.2f}"}
                                                       for c in credits_on.get(i.id, [])],
                                   "applied_to_invoice_id": str(i.applied_to_invoice_id) if i.applied_to_invoice_id else None})
    for g in out:
        out[g]["totals"] = _totals(counted[g], due)
    # what is owed once the open credit notes are taken off
    out["net"] = _totals([i for g in out if g != "net" for i in counted[g]], due)
    out["duplicates_left_out"] = len(dups)
    # taka equivalents from the rates an admin typed in, each with its rate and date
    known = fx.load(db)
    out["bdt"] = {g: fx.convert_totals(out[g]["totals"], known, today) for g in (*GROUPS, "credits", "awaiting_bank")}
    out["bdt"]["net"] = fx.convert_totals(out["net"], known, today)
    # everything here is already text and plain numbers: skip the generic encoder, which is most of the time on a long list
    return JSONResponse({"today": str(today), **out})


class CreditIn(BaseModel):
    invoice_id: uuid.UUID | None = None  # empty clears it


@router.post("/invoices/{credit_id}/credit-target")
def set_credit_target(credit_id: uuid.UUID, body: CreditIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """Sets a credit note against an open invoice of the same supplier and currency, or clears it."""
    note = db.scalar(select(Invoice).where(Invoice.id == credit_id).with_for_update())
    if note is None or not credit.is_credit(note):
        raise HTTPException(422, "Only a credit note can be set against an invoice.")
    if credit.used(db, note):
        raise HTTPException(409, "This credit note was already taken off an invoice in a payment file.")
    if body.invoice_id is None:
        note.applied_to_invoice_id = None
    else:
        target = db.scalar(select(Invoice).where(Invoice.id == body.invoice_id).with_for_update())
        if target is None or not credit.can_take_credit(target):
            raise HTTPException(409, "That invoice is paid, in a bank file or not an invoice.")
        if not note.supplier_norm or target.supplier_norm != note.supplier_norm or target.currency != note.currency:
            raise HTTPException(422, "A credit note can only be set against the same supplier's invoice in the same currency.")
        note.applied_to_invoice_id = target.id
    db.add(Correction(invoice_id=note.id, field="credit_target", old_value=None,
                      new_value=str(body.invoice_id) if body.invoice_id else None, reason="credit note set by hand", corrected_by=actor.name, corrected_by_id=actor.user_id))
    db.commit()
    return {"id": str(note.id), "applied_to_invoice_id": str(note.applied_to_invoice_id) if note.applied_to_invoice_id else None}


class RunIn(BaseModel):
    planned_date: date
    invoice_ids: list[uuid.UUID]
    name: str | None = None


class RunPatch(BaseModel):
    planned_date: date | None = None
    name: str | None = None
    add: list[uuid.UUID] = []
    remove: list[uuid.UUID] = []


class FileIn(BaseModel):
    format: str = "pain001"


def _run(db, run_id, lock: bool = False) -> PaymentRun:
    q = select(PaymentRun).where(PaymentRun.id == run_id)
    r = db.scalar(q.with_for_update().execution_options(populate_existing=True) if lock else q)
    if not r:
        raise HTTPException(404, "Payment run not found.")
    return r


def _run_totals(db, r: PaymentRun, invs) -> dict[str, str]:
    """What the bank sends: the payments once the file is made, before that the invoices less their credit notes."""
    if r.batch_id:
        sums: dict[str, Decimal] = defaultdict(Decimal)
        for p in db.scalars(select(PaymentItem).where(PaymentItem.run_id == r.id)):
            sums[p.currency] += p.amount
        return {c: f"{v:.2f}" for c, v in sorted(sums.items())}
    on = credit.applied(db, [i.id for i in invs])
    return _totals(invs, {i.id: credit.amount_due(i, on[i.id]) for i in invs if on.get(i.id)})


def _run_head(r: PaymentRun, count: int, totals: dict) -> dict:
    return {"id": str(r.id), "name": r.name, "planned_date": str(r.planned_date), "status": r.status,
            "created_by": r.created_by, "created_at": r.created_at.isoformat() if r.created_at else None,
            "batch_id": str(r.batch_id) if r.batch_id else None, "paid_by": r.paid_by,
            "paid_at": r.paid_at.isoformat() if r.paid_at else None, "invoice_count": count, "totals": totals}


def _run_out(db, r: PaymentRun, detail: bool = False) -> dict:
    if r.batch_id:
        invs = db.scalars(select(Invoice).join(PaymentItem, PaymentItem.invoice_id == Invoice.id)
                          .where(PaymentItem.run_id == r.id).order_by(Invoice.due_date.asc().nullslast())).all()
    else:
        invs = db.scalars(select(Invoice).where(Invoice.payment_run_id == r.id).order_by(Invoice.due_date.asc().nullslast())).all()
    out = _run_head(r, len(invs), _run_totals(db, r, invs))
    if detail:
        out["invoices"] = [{**inv_summary(i), "due_date": str(i.due_date) if i.due_date else None,
                            "bank_account": i.bank_account} for i in invs]
        items = list(db.scalars(select(PaymentItem).where(PaymentItem.run_id == r.id).order_by(PaymentItem.created_at, PaymentItem.id)))
        out["items"] = [item_out(p) for p in items]
        # per supplier and currency: what the invoices come to, what is withheld, and what the bank sends
        per: dict = {}
        for p in items:
            k = (p.creditor_name or "", p.currency)
            row = per.setdefault(k, {"supplier": k[0], "currency": k[1], "gross": Decimal(0), "vds": Decimal(0), "tds": Decimal(0), "net": Decimal(0)})
            row["gross"] += p.gross if p.gross is not None else p.amount
            row["vds"] += p.vds or 0
            row["tds"] += p.tds or 0
            row["net"] += p.amount
        out["by_supplier"] = [{k: (f"{v:.2f}" if isinstance(v, Decimal) else v) for k, v in row.items()} for row in per.values()]
    return out


def item_out(p: PaymentItem) -> dict:
    return {"id": str(p.id), "invoice_id": str(p.invoice_id), "run_id": str(p.run_id) if p.run_id else None,
            "end_to_end_id": p.end_to_end_id, "amount": f"{p.amount:.2f}", "currency": p.currency,
            "creditor_name": p.creditor_name, "status": p.status, "source": p.source, "created_by": p.created_by,
            "sent_at": p.sent_at.isoformat() if p.sent_at else None,
            "confirmed_at": p.confirmed_at.isoformat() if p.confirmed_at else None,
            "failed_at": p.failed_at.isoformat() if p.failed_at else None,
            "gross": f"{p.gross:.2f}" if p.gross is not None else None, "vds": f"{p.vds:.2f}" if p.vds is not None else None,
            "tds": f"{p.tds:.2f}" if p.tds is not None else None}


def _attach(db, r: PaymentRun, ids: list[uuid.UUID], actor: Actor):
    ids = list(dict.fromkeys(ids))
    invs = db.scalars(select(Invoice).where(Invoice.id.in_(ids)).order_by(Invoice.id).with_for_update()).all()
    if len(invs) != len(ids):
        raise HTTPException(404, "Some invoices were not found.")
    bad = [i.invoice_number or str(i.id)[:8] for i in invs
           if i.status != "approved" or i.paid_at or i.payment_batch_id or (i.payment_run_id and i.payment_run_id != r.id)]
    if bad:
        raise HTTPException(409, f"Only approved invoices that are not paid or planned elsewhere can join a run: {', '.join(bad)}.")
    notes = [i.invoice_number or str(i.id)[:8] for i in invs if is_credit(i)]
    if notes:
        raise HTTPException(422, f"A credit note is set against an invoice, not paid: {', '.join(notes)}.")
    for i in invs:
        i.payment_run_id = r.id
        db.add(Correction(invoice_id=i.id, field="payment", new_value=r.name, reason="added to a payment run", corrected_by=actor.name))


@router.get("/payment-runs")
def list_runs(db: Session = Depends(get_db)):
    """The newest hundred, with their invoices and payments read together."""
    rows = db.scalars(select(PaymentRun).order_by(PaymentRun.planned_date.desc(), PaymentRun.created_at.desc()).limit(100)).all()
    made, drafts = [r.id for r in rows if r.batch_id], [r.id for r in rows if not r.batch_id]
    paid, planned = defaultdict(list), defaultdict(list)
    for rid, amount, ccy in db.execute(select(PaymentItem.run_id, PaymentItem.amount, PaymentItem.currency).where(PaymentItem.run_id.in_(made))):
        paid[rid].append((amount, ccy))
    for i in db.scalars(select(Invoice).options(*SUMMARY).where(Invoice.payment_run_id.in_(drafts))):
        planned[i.payment_run_id].append(i)
    out = []
    for r in rows:
        if r.batch_id:
            sums: dict[str, Decimal] = defaultdict(Decimal)
            for amount, ccy in paid[r.id]:
                sums[ccy] += amount
            out.append(_run_head(r, len(paid[r.id]), {c: f"{v:.2f}" for c, v in sorted(sums.items())}))
        else:
            out.append(_run_head(r, len(planned[r.id]), _run_totals(db, r, planned[r.id])))
    return out


@router.post("/payment-runs", status_code=201)
def create_run(body: RunIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    if not body.invoice_ids:
        raise HTTPException(422, "Choose at least one invoice.")
    name = (body.name or "").strip()[:120] or f"Payment run {body.planned_date.isoformat()}"
    r = PaymentRun(name=name, planned_date=body.planned_date, created_by=actor.name)
    db.add(r)
    db.flush()
    _attach(db, r, body.invoice_ids, actor)
    db.commit()
    return _run_out(db, r, detail=True)


@router.get("/payment-runs/{run_id}")
def get_run(run_id: uuid.UUID, db: Session = Depends(get_db)):
    return _run_out(db, _run(db, run_id), detail=True)


@router.patch("/payment-runs/{run_id}")
def change_run(run_id: uuid.UUID, body: RunPatch, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    r = _run(db, run_id, lock=True)
    if r.status != "draft":
        raise HTTPException(409, "The bank file for this run is made; it can no longer change.")
    if body.planned_date:
        r.planned_date = body.planned_date
    if body.name and body.name.strip():
        r.name = body.name.strip()[:120]
    if body.add:
        _attach(db, r, body.add, actor)
    for i in db.scalars(select(Invoice).where(Invoice.id.in_(body.remove), Invoice.payment_run_id == r.id)):
        i.payment_run_id = None
        db.add(Correction(invoice_id=i.id, field="payment", old_value=r.name, reason="removed from a payment run", corrected_by=actor.name))
    db.commit()
    return _run_out(db, r, detail=True)


@router.delete("/payment-runs/{run_id}", status_code=204)
def drop_run(run_id: uuid.UUID, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    r = _run(db, run_id, lock=True)
    if r.status != "draft":
        raise HTTPException(409, "The bank file for this run is made; it cannot be dropped.")
    for i in db.scalars(select(Invoice).where(Invoice.payment_run_id == r.id)):
        i.payment_run_id = None
    db.delete(r)
    db.commit()


@router.post("/payment-runs/{run_id}/file")
def run_file(run_id: uuid.UUID, body: FileIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    if actor.role != "approver":
        raise HTTPException(403, "Only an approver can make the bank file.")
    if body.format not in ("pain001", "csv"):
        raise HTTPException(422, "format must be pain001 or csv.")
    r = db.scalar(select(PaymentRun).where(PaymentRun.id == run_id).with_for_update())
    if not r:
        raise HTTPException(404, "Payment run not found.")
    if r.status != "draft":
        raise HTTPException(409, "This run already has its bank file.")
    invs = db.scalars(select(Invoice).where(Invoice.payment_run_id == r.id).order_by(Invoice.id).with_for_update()).all()
    if not invs:
        raise HTTPException(422, "The run has no invoices.")
    b = build_batch(db, invs, body.format, r.planned_date, actor, run_id=r.id)
    r.batch_id, r.status = b.id, "file_made"
    db.commit()
    return {**_run_out(db, r), "file": {"id": str(b.id), "filename": b.filename}}


@router.post("/payment-runs/{run_id}/sent")
def mark_sent(run_id: uuid.UUID, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """The approver has handed the bank file to the bank. Nothing is paid yet:
    an invoice counts as paid only when its payment is confirmed."""
    if actor.role != "approver":
        raise HTTPException(403, "Only an approver can mark a bank file as sent.")
    r = db.scalar(select(PaymentRun).where(PaymentRun.id == run_id).with_for_update())
    if not r:
        raise HTTPException(404, "Payment run not found.")
    if r.status == "draft":
        raise HTTPException(409, "Make the bank file before marking it sent.")
    ids = list(db.scalars(select(PaymentItem.id).where(PaymentItem.run_id == r.id, PaymentItem.status == "file_created")
                          .order_by(PaymentItem.id)))
    if not ids:
        raise HTTPException(409, "This bank file was already sent.")
    for item_id in ids:
        payment_state.move(db, item_id, "sent", actor.name, actor.user_id, "manual", "bank file handed to the bank")
    db.commit()
    db.refresh(r)
    return _run_out(db, r)
