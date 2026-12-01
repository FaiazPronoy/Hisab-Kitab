"""Bank statements: upload, read, reconcile against our payments, and the few
decisions a person makes on what the rules could not settle."""
import csv
import io
import uuid
from datetime import date

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.deps import Actor, approver, get_actor, uploads_on
from app.core.config import get_settings
from app.api.routers.payruns import item_out
from app.db.models import BankProfile, BankStatement, BankStatementLine, Invoice, PaymentItem
from app.db.session import get_db
from app.pipeline import accounting, payment_state
from app.pipeline.ingest import IngestError
from app.pipeline.reconcile import apply, statements

router = APIRouter(tags=["bank reconciliation"])
MIN_REASON = 10
FIELDS = set(statements.SYNONYMS)


def _approver(actor: Actor):
    if actor.role != "approver":
        raise HTTPException(403, "Only an approver can settle a bank line.")


def _money(v):
    return None if v is None else f"{v:.2f}"


def statement_out(s: BankStatement) -> dict:
    return {"id": str(s.id), "filename": s.filename, "format": s.format, "account": s.account, "currency": s.currency,
            "opening_balance": _money(s.opening_balance), "closing_balance": _money(s.closing_balance),
            "opening_date": str(s.opening_date) if s.opening_date else None, "closing_date": str(s.closing_date) if s.closing_date else None,
            "balance_ok": s.balance_ok, "balance_difference": _money(s.balance_difference), "lines_in_file": s.lines_in_file,
            "lines_added": s.lines_added, "lines_known": s.lines_known, "uploaded_by": s.uploaded_by,
            "created_at": s.created_at.isoformat() if s.created_at else None}


def line_out(ln: BankStatementLine) -> dict:
    return {"id": ln.id, "statement_id": str(ln.statement_id), "booking_date": str(ln.booking_date) if ln.booking_date else None,
            "amount": _money(ln.amount), "currency": ln.currency, "end_to_end_id": ln.end_to_end_id,
            "bank_reference": ln.bank_reference, "counterparty_name": ln.counterparty_name,
            "counterparty_account": ln.counterparty_account, "description": ln.description, "status": ln.status,
            "payment_item_ids": ln.payment_item_ids or [], "tier": ln.tier, "problem": ln.problem, "reason": ln.reason,
            "evidence": ln.evidence or {}, "decided_by": ln.decided_by}


class ProfileIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    mapping: dict[str, str]
    day_first: bool = True
    currency: str | None = None


@router.get("/bank-profiles")
def profiles(db: Session = Depends(get_db)):
    return [{"id": p.id, "name": p.name, "mapping": p.mapping, "day_first": p.day_first, "currency": p.currency}
            for p in db.scalars(select(BankProfile).order_by(BankProfile.name))]


@router.post("/bank-profiles", status_code=201)
def save_profile(body: ProfileIn, db: Session = Depends(get_db), actor: Actor = Depends(approver)):
    """Saves how one bank's export is laid out, {field: header text}, for its next statements."""
    unknown = set(body.mapping) - FIELDS
    if unknown:
        raise HTTPException(422, f"Unknown fields: {', '.join(sorted(unknown))}.")
    if "booking_date" not in body.mapping or not ({"amount", "debit", "credit"} & set(body.mapping)):
        raise HTTPException(422, "A mapping needs booking_date and amount, or debit and credit.")
    p = db.scalar(select(BankProfile).where(BankProfile.name == body.name.strip()))
    if p is None:
        p = BankProfile(name=body.name.strip()[:80], created_by=actor.name)
        db.add(p)
    p.mapping, p.day_first, p.currency = body.mapping, body.day_first, (body.currency or None)
    db.commit()
    return {"id": p.id, "name": p.name}


@router.post("/bank-statements", status_code=201, dependencies=[Depends(uploads_on)])
def upload(file: UploadFile = File(...), profile: str | None = Form(None), db: Session = Depends(get_db),
                 actor: Actor = Depends(get_actor)):
    """Reads the statement, adds the lines not seen before, then runs reconciliation."""
    prof = db.scalar(select(BankProfile).where(BankProfile.name == profile)) if profile else None
    if profile and prof is None:
        raise HTTPException(422, f"No saved column mapping called {profile}.")
    data = file.file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)
    try:
        stmt = apply.import_statement(db, file.filename or "statement", data, prof, actor.name, actor.user_id)
        result = apply.reconcile(db)
        db.commit()
    except statements.StatementError as e:
        db.rollback()
        raise HTTPException(422, str(e))
    except IngestError as e:
        db.rollback()
        raise HTTPException(422, e.message)
    except payment_state.PaymentStateError as e:
        db.rollback()
        raise HTTPException(409, f"A payment changed while the statement was read. Try again. ({e})")
    except IntegrityError:
        db.rollback()
        raise HTTPException(409, "This statement is being read by another request. Try again in a moment.")
    return {**statement_out(stmt), "reconciliation": result}


@router.get("/bank-statements")
def list_statements(db: Session = Depends(get_db)):
    rows = db.scalars(select(BankStatement).order_by(BankStatement.created_at.desc()).limit(100))
    return [statement_out(s) for s in rows]


@router.get("/bank-statements/{statement_id}")
def get_statement(statement_id: uuid.UUID, db: Session = Depends(get_db)):
    s = db.get(BankStatement, statement_id)
    if not s:
        raise HTTPException(404, "Statement not found.")
    lines = db.scalars(select(BankStatementLine).where(BankStatementLine.statement_id == s.id)
                       .order_by(BankStatementLine.booking_date, BankStatementLine.id))
    return {**statement_out(s), "lines": [line_out(ln) for ln in lines]}


@router.post("/reconciliation/run")
def run(db: Session = Depends(get_db)):
    """Runs the rules again over every line still open, for example after new payments were sent."""
    try:
        result = apply.reconcile(db)
    except payment_state.PaymentStateError as e:
        db.rollback()
        raise HTTPException(409, f"A payment changed while the lines were read. Try again. ({e})")
    db.commit()
    return result


def _payment_views(db, item_ids: set[str]) -> dict[str, dict]:
    """Payment id -> the payment with its invoice's number and supplier, read in one query."""
    if not item_ids:
        return {}
    rows = db.execute(select(PaymentItem, Invoice.invoice_number, Invoice.supplier_name).join(Invoice, Invoice.id == PaymentItem.invoice_id)
                      .where(PaymentItem.id.in_([uuid.UUID(i) for i in item_ids])))
    return {str(p.id): {**item_out(p), "invoice_number": number, "creditor_account": p.creditor_account, "supplier_name": supplier}
            for p, number, supplier in rows}


@router.get("/reconciliation")
def overview(today: date | None = None, db: Session = Depends(get_db)):
    """Three lists for the page: confirmed, needs attention, and unmatched bank lines.
    Needs attention also holds payments sent long ago that no statement confirmed."""
    def lines(*states, limit=200):
        q = select(BankStatementLine).where(BankStatementLine.status.in_(states)).order_by(BankStatementLine.booking_date.desc(),
                                                                                         BankStatementLine.id.desc()).limit(limit)
        rows = list(db.scalars(q))
        views = _payment_views(db, {i for ln in rows for i in (ln.payment_item_ids or [])})
        return [{**line_out(ln), "payments": [views[i] for i in (ln.payment_item_ids or []) if i in views]} for ln in rows]
    counts = dict(db.execute(select(BankStatementLine.status, func.count()).group_by(BankStatementLine.status)).all())
    late = apply.stale_payments(db, today)
    views = _payment_views(db, {str(p.id) for p in late})
    stale = [{**views[str(p.id)], "sent_at": p.sent_at.isoformat() if p.sent_at else None} for p in late]
    return {"counts": counts, "confirmed": lines("confirmed", "returned", "failed", "resolved"),
            "needs_attention": lines("exception", "suggested"), "unmatched": lines("unmatched"), "stale_payments": stale}


@router.get("/reconciliation/export.csv")
def export_lines(db: Session = Depends(get_db)):
    """Every bank line with its decision, for a spreadsheet. A cell that starts
    with = + - or @ is prefixed with a quote, so it cannot run as a formula."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    cols = ["booking_date", "amount", "currency", "end_to_end_id", "bank_reference", "counterparty_name",
            "counterparty_account", "description", "status", "tier", "problem", "reason"]
    w.writerow(cols)
    for ln in db.scalars(select(BankStatementLine).order_by(BankStatementLine.booking_date, BankStatementLine.id)):
        row = line_out(ln)
        w.writerow([accounting._cell(row[c]) for c in cols])
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": 'attachment; filename="bank-reconciliation.csv"'})


class DecideIn(BaseModel):
    action: str  # accept | confirm | fail | ignore
    item_id: uuid.UUID | None = None
    reason: str = ""


@router.post("/bank-lines/{line_id}/decide")
def decide(line_id: int, body: DecideIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """A person settles a suggestion or an exception. accept: confirm the suggested
    payment(s); confirm: this line paid the payment item_id; fail: the payment did not
    go; ignore: the line is not one of ours. A reason is always kept. Confirming
    keeps the four-eyes rule: not by whoever made the bank file."""
    _approver(actor)
    reason = body.reason.strip()
    if len(reason) < MIN_REASON:
        raise HTTPException(422, f"Write why, in at least {MIN_REASON} characters.")
    ln = db.scalar(select(BankStatementLine).where(BankStatementLine.id == line_id).with_for_update())
    if ln is None:
        raise HTTPException(404, "Bank line not found.")
    if ln.status not in ("suggested", "exception", "unmatched"):
        raise HTTPException(409, f"This line is already {ln.status}.")
    payload = {"line_id": ln.id, "decision": body.action}
    try:
        if body.action in ("accept", "confirm"):
            ids = [str(body.item_id)] if body.action == "confirm" and body.item_id else (ln.payment_item_ids or [])
            if not ids:
                raise HTTPException(422, "Say which payment this line paid.")
            if ln.amount >= 0:
                raise HTTPException(422, "Money came in on this line, so it cannot have paid anything.")
            items = [db.get(PaymentItem, uuid.UUID(i)) for i in ids]
            if any(p is None for p in items):
                raise HTTPException(404, "Payment not found.")
            if any(apply.made_the_file(p, actor.name, actor.user_id) for p in items):
                raise HTTPException(403, "You made this bank file, so another approver has to confirm the payment.")
            apply.confirm_items(db, [p.id for p in items], actor.name, actor.user_id, "statement_review", reason, payload)
            ln.status, ln.payment_item_ids = "resolved", ids
        elif body.action == "fail":
            if not ln.payment_item_ids:
                raise HTTPException(422, "This line names no payment, so there is none to mark as failed.")
            for i in ln.payment_item_ids:
                payment_state.move(db, uuid.UUID(i), "failed", actor.name, actor.user_id, "statement_review", reason, payload)
            ln.status = "resolved"
        elif body.action == "ignore":
            ln.status = "ignored"
        else:
            raise HTTPException(422, "action must be accept, confirm, fail or ignore.")
    except LookupError:
        db.rollback()
        raise HTTPException(404, "Payment not found.")
    except payment_state.PaymentStateError as e:
        db.rollback()
        raise HTTPException(409, str(e))
    ln.reason = f"{ln.reason or ''} Settled by {actor.name}: {reason}".strip()
    ln.decided_by = actor.name
    db.commit()
    return line_out(ln)
