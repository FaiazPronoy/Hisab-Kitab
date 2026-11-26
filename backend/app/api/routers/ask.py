"""POST /ask: a question about the ledger answered by one fixed, parameterised
query (app/pipeline/ask.py picks it). The answer is the rows and the filter used."""
from collections import defaultdict
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.routers.payruns import UNPAID, _invoice_rows, duplicate_of, is_credit
from app.api.serialize import inv_summary
from app.core.config import get_settings
from app.core.logging import log as jlog
from app.db.models import Document, Invoice
from app.db.session import get_db
from app.pipeline import ask
from app.pipeline.extract.normalize import norm_supplier

import logging

router = APIRouter(tags=["ask"])
logger = logging.getLogger(__name__)
ROW_LIMIT = 200


class AskIn(BaseModel):
    question: str = Field(min_length=2, max_length=300)
    today: date | None = None


def suppliers(db) -> list[str]:
    """One display name per supplier key, from invoices on file."""
    seen: dict[str, str] = {}
    for name, key in db.execute(select(Invoice.supplier_name, Invoice.supplier_norm).where(Invoice.supplier_norm.is_not(None))):
        if name and key not in seen:
            seen[key] = name
    return sorted(seen.values())


def _row(i: Invoice) -> dict:
    s = inv_summary(i)
    return {k: s[k] for k in ("id", "invoice_number", "supplier_name", "invoice_date", "currency", "total", "status")} | {
        "due_date": str(i.due_date or i.terms_due_date) if (i.due_date or i.terms_due_date) else None,
        "paid_at": i.paid_at.date().isoformat() if i.paid_at else None}


def _totals(invs) -> dict[str, str]:
    sums: dict[str, Decimal] = defaultdict(Decimal)
    for i in invs:
        if i.total is not None and i.currency:
            sums[i.currency] += -abs(i.total) if is_credit(i) else i.total
    return {c: f"{v:.2f}" for c, v in sorted(sums.items())}


def run(db, p: ask.Parsed, today: date) -> tuple[list[Invoice], str, list[dict] | None]:
    """The fixed queries. Returns invoices, the filter in words, and grouped rows for top_owed."""
    s = p.slots
    unpaid = _invoice_rows(db).where(Invoice.status.in_(UNPAID))
    by_supplier = (lambda q: q.where(Invoice.supplier_norm == norm_supplier(s["supplier"]))) if s.get("supplier") else (lambda q: q)
    if p.intent == "owed_to_supplier":
        invs = db.scalars(by_supplier(unpaid).order_by(Invoice.due_date.asc().nullslast())).all()
        return _no_copies(db, invs), f"unpaid invoices from {s['supplier']}, credit notes taken off", None
    if p.intent == "overdue":
        due = Invoice.due_date.is_not(None) & (Invoice.due_date < today) | Invoice.due_date.is_(None) & (Invoice.terms_due_date < today)
        q = by_supplier(unpaid.where(due, Invoice.doc_type != "credit_note"))
        if s.get("currency"):
            q = q.where(Invoice.currency == s["currency"])
        if s.get("min_amount"):
            q = q.where(Invoice.total > Decimal(s["min_amount"]))
        invs = _no_copies(db, db.scalars(q.order_by(Invoice.total.desc())).all())
        words = ["unpaid invoices past their due date on " + today.isoformat()]
        if s.get("min_amount"):
            words.append(f"above {s['min_amount']}" + (f" {s['currency']}" if s.get("currency") else ""))
        elif s.get("currency"):
            words.append(f"in {s['currency']}")
        if s.get("supplier"):
            words.append(f"from {s['supplier']}")
        return invs, ", ".join(words), None
    if p.intent == "paid_in_period":
        start = date(s["year"], s["month"], 1)
        end = date(s["year"] + (s["month"] == 12), s["month"] % 12 + 1, 1)
        lo, hi = datetime.combine(start, time(), timezone.utc), datetime.combine(end, time(), timezone.utc)
        q = by_supplier(select(Invoice).join(Document).where(Invoice.paid_at >= lo, Invoice.paid_at < hi))
        invs = db.scalars(q.order_by(Invoice.paid_at)).all()
        return invs, f"invoices the bank confirmed as paid in {start:%B %Y}" + (f", from {s['supplier']}" if s.get("supplier") else ""), None
    if p.intent == "due_soon":
        until = today + timedelta(days=s["days"])
        due = (Invoice.due_date >= today) & (Invoice.due_date <= until) | Invoice.due_date.is_(None) & (Invoice.terms_due_date >= today) & (Invoice.terms_due_date <= until)
        invs = _no_copies(db, db.scalars(unpaid.where(due, Invoice.doc_type != "credit_note").order_by(Invoice.due_date)).all())
        return invs, f"unpaid invoices due from {today.isoformat()} to {until.isoformat()}", None
    if p.intent == "top_owed":
        invs = _no_copies(db, db.scalars(unpaid).all())
        groups: dict = defaultdict(list)
        for i in invs:
            if i.currency and i.total is not None:
                groups[(i.supplier_name or "Unknown supplier", i.currency)].append(i)
        rows = sorted(({"supplier_name": k[0], "currency": k[1], "invoices": len(v), "total": _totals(v)[k[1]]} for k, v in groups.items()),
                      key=lambda r: (r["currency"], -Decimal(r["total"])))
        top: list[dict] = []
        for ccy in sorted({r["currency"] for r in rows}):
            top += [r for r in rows if r["currency"] == ccy][: s["limit"]]
        return invs, f"the {s['limit']} suppliers we owe the most in each currency, unpaid invoices, credit notes taken off", top
    if p.intent == "waiting_review":
        invs = db.scalars(select(Invoice).join(Document).where(Invoice.status == "needs_review").order_by(Invoice.created_at)).all()
        return list(invs), "invoices waiting for a reviewer", None
    return [], "", None


def _no_copies(db, invs):
    dups = duplicate_of(db, invs)
    return [i for i in invs if i.id not in dups]


@router.post("/ask")
def ask_ledger(body: AskIn, db: Session = Depends(get_db)):
    today = body.today or date.today()
    names = suppliers(db)
    path, parsed = "rules", None
    if get_settings().llm_provider != "mock":
        try:
            parsed = ask.parse_model(db, body.question, names, today)
            path = "model"
        except Exception as e:  # the model is down or over budget: the rules still answer
            jlog(logger, "ask model failed", error=type(e).__name__)
            parsed = None
        if parsed is None:
            path = "rules (model unavailable)"
    if parsed is None:
        parsed = ask.parse_rules(body.question, names, today)
    if parsed.intent == "unknown":
        return {"path": path, "intent": "unknown", "slots": {}, "problems": parsed.problems, "filter": None, "rows": [],
                "totals": {}, "examples": ["How much do we owe Bengal Steel?", "Overdue invoices above 1 lakh",
                                           "What did we pay in October?", "কোন ইনভয়েস রিভিউয়ের অপেক্ষায়?"]}
    invs, words, grouped = run(db, parsed, today)
    return {"path": path, "intent": parsed.intent, "slots": parsed.slots, "problems": parsed.problems, "filter": words,
            "count": len(invs), "rows": grouped if grouped is not None else [_row(i) for i in invs[:ROW_LIMIT]],
            "grouped": grouped is not None, "totals": _totals(invs), "truncated": grouped is None and len(invs) > ROW_LIMIT}
