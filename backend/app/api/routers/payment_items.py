"""One payment per invoice in a bank file: read it, read its history, and the
few moves a person may make by hand. Confirming by hand is an override for an
approver who has proof from the bank; it needs a written reason, is logged,
and is refused to whoever made that bank file (four eyes)."""
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Actor, get_actor
from app.api.routers.payruns import item_out
from app.db.models import PaymentEvent, PaymentItem
from app.db.session import get_db
from app.pipeline import payment_state

router = APIRouter(tags=["payments"])
MIN_REASON = 10


class ReasonIn(BaseModel):
    reason: str = ""


def _approver(actor: Actor):
    if actor.role != "approver":
        raise HTTPException(403, "Only an approver can change a payment.")


def _reason(body: ReasonIn) -> str:
    text = body.reason.strip()
    if len(text) < MIN_REASON:
        raise HTTPException(422, f"Write why, in at least {MIN_REASON} characters.")
    return text[:500]


def _item(db, item_id) -> PaymentItem:
    p = db.get(PaymentItem, item_id)
    if not p:
        raise HTTPException(404, "Payment not found.")
    return p


def _move(db, item_id, to_state: str, actor: Actor, source: str, reason: str | None) -> dict:
    try:
        p = payment_state.move(db, item_id, to_state, actor.name, actor.user_id, source, reason)
    except LookupError:
        raise HTTPException(404, "Payment not found.")
    except payment_state.PaymentStateError as e:
        db.rollback()
        raise HTTPException(409, str(e))
    db.commit()
    return item_out(p)


def made_the_file(p: PaymentItem, actor: Actor) -> bool:
    if p.created_by_id is not None and actor.user_id is not None:
        return p.created_by_id == actor.user_id
    return (p.created_by or "") == actor.name


@router.get("/payment-items/{item_id}")
def get_item(item_id: uuid.UUID, db: Session = Depends(get_db)):
    return item_out(_item(db, item_id))


@router.get("/payment-items/{item_id}/timeline")
def timeline(item_id: uuid.UUID, db: Session = Depends(get_db)):
    """Every state change of one payment, oldest first, read from the event log."""
    _item(db, item_id)
    rows = db.scalars(select(PaymentEvent).where(PaymentEvent.payment_item_id == item_id).order_by(PaymentEvent.id))
    return [{"id": e.id, "event_type": e.event_type, "from_state": e.from_state, "to_state": e.to_state,
             "actor_name": e.actor_name, "source": e.source, "reason": e.reason, "payload": e.payload or {},
             "created_at": e.created_at.isoformat()} for e in rows]


@router.post("/payment-items/{item_id}/confirm")
def confirm_by_hand(item_id: uuid.UUID, body: ReasonIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    _approver(actor)
    reason = _reason(body)
    if made_the_file(_item(db, item_id), actor):
        raise HTTPException(403, "You made this bank file, so another approver has to confirm the payment.")
    return _move(db, item_id, "confirmed", actor, "manual_override", reason)


@router.post("/payment-items/{item_id}/fail")
def mark_failed(item_id: uuid.UUID, body: ReasonIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    _approver(actor)
    return _move(db, item_id, "failed", actor, "manual", _reason(body))


@router.post("/payment-items/{item_id}/return")
def mark_returned(item_id: uuid.UUID, body: ReasonIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    _approver(actor)
    return _move(db, item_id, "returned", actor, "manual", _reason(body))


@router.post("/payment-items/{item_id}/cancel")
def cancel(item_id: uuid.UUID, body: ReasonIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    _approver(actor)
    return _move(db, item_id, "cancelled", actor, "manual", _reason(body))


@router.get("/payment-events/verify")
def verify(db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """Checks the hash chain of the payment history. Approvers only."""
    _approver(actor)
    return payment_state.verify_chain(db)
