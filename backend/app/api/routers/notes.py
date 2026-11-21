"""Reviewer notes on an invoice. Writing @username mentions a colleague, who
finds the note under "Mentions". Every note is also written to the invoice's
audit log, so the history shows who said what and when."""
import re
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Actor, get_actor
from app.db.models import Correction, Invoice, InvoiceNote, User
from app.db.session import get_db

router = APIRouter(tags=["notes"])
MENTION = re.compile(r"@([A-Za-z0-9_.]{2,50})")
MAX_NOTE = 2000


class NoteIn(BaseModel):
    body: str


def _out(n: InvoiceNote) -> dict:
    return {"id": n.id, "invoice_id": str(n.invoice_id), "author": n.author, "body": n.body,
            "mentions": n.mentions or [], "created_at": n.created_at.isoformat() if n.created_at else None}


@router.get("/invoices/{invoice_id}/notes")
def list_notes(invoice_id: uuid.UUID, db: Session = Depends(get_db)):
    rows = db.scalars(select(InvoiceNote).where(InvoiceNote.invoice_id == invoice_id).order_by(InvoiceNote.id)).all()
    return [_out(n) for n in rows]


@router.post("/invoices/{invoice_id}/notes", status_code=201)
def add_note(invoice_id: uuid.UUID, body: NoteIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    if not db.get(Invoice, invoice_id):
        raise HTTPException(404, "Invoice not found.")
    text = body.body.strip()
    if not text:
        raise HTTPException(422, "Write something before adding the note.")
    if len(text) > MAX_NOTE:
        raise HTTPException(422, f"A note can be at most {MAX_NOTE} characters.")
    asked = {m.lower().rstrip(".") for m in MENTION.findall(text)}
    known = set(db.scalars(select(User.username).where(User.username.in_(asked), User.active.is_(True)))) if asked else set()
    n = InvoiceNote(invoice_id=invoice_id, author=actor.name, author_id=actor.user_id, body=text, mentions=sorted(known))
    db.add(n)
    db.add(Correction(invoice_id=invoice_id, field="note", new_value=text[:500], reason="note", corrected_by=actor.name,
                      corrected_by_id=actor.user_id))
    db.commit()
    db.refresh(n)
    return _out(n)


@router.get("/notes/mentions")
def my_mentions(db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """Notes that mention the signed-in reviewer, newest first, with the invoice they are on."""
    if not actor.username:
        return []
    rows = db.execute(select(InvoiceNote, Invoice).join(Invoice, Invoice.id == InvoiceNote.invoice_id)
                      .where(InvoiceNote.mentions.contains([actor.username])).order_by(InvoiceNote.id.desc()).limit(50)).all()
    return [{**_out(n), "supplier_name": i.supplier_name, "invoice_number": i.invoice_number, "status": i.status} for n, i in rows]
