"""Where a payment stands, and the only code allowed to move it.

A payment item is one invoice in one bank file. It moves like this:

    file_created -> sent -> confirmed -> returned
         |            |---> failed
         v            |---> exception -> confirmed / failed
     cancelled

Anything else is refused. Every move locks the item's row, writes one event
to payment_events in the same transaction, and keeps the invoice in step:
paid_at is set only when the bank confirms, and cleared again if the money
comes back. The events form a SHA-256 hash chain, so a changed or removed
row is found by verify_chain(), which also checks that every payment stands
where its last event left it, so events cut off the end are found too."""
import hashlib
import json
import uuid
from datetime import datetime, timezone

from sqlalchemy import select, text

from app.db.models import Correction, Invoice, PaymentEvent, PaymentItem, PaymentRun

ALLOWED = {
    ("file_created", "sent"), ("file_created", "cancelled"),
    ("sent", "confirmed"), ("sent", "failed"), ("sent", "exception"),
    ("exception", "confirmed"), ("exception", "failed"),
    ("confirmed", "returned"),
}
# an invoice can be planned again only when none of its items is in these states
ACTIVE = ("file_created", "sent", "exception", "confirmed")
# after these the invoice is free again: the money did not go, or came back
RELEASED = ("cancelled", "failed", "returned")
GENESIS = "0" * 64
# one number for the whole chain: two writers never read the same last hash
CHAIN_LOCK = 4_711_001


class PaymentStateError(Exception):
    """A move the state machine does not allow. The API answers 409."""


def end_to_end_id(item_id: uuid.UUID) -> str:
    """The bank reference for one payment: "HK" and 32 hex digits, 34 characters,
    unique because the item id is, and only letters and digits, which every
    bank's Latin character set accepts (EPC guidance: 1 to 35 characters, no
    leading, trailing or double slash)."""
    return "HK" + item_id.hex.upper()


def _utc(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="microseconds")


def canonical(e: PaymentEvent) -> str:
    """The event as stable JSON: sorted keys, no spaces, every value a string or null."""
    body = {
        "payment_item_id": str(e.payment_item_id), "run_id": str(e.run_id) if e.run_id else None,
        "event_type": e.event_type, "from_state": e.from_state, "to_state": e.to_state,
        "actor_id": str(e.actor_id) if e.actor_id is not None else None, "actor_name": e.actor_name,
        "source": e.source, "reason": e.reason, "payload": e.payload or {}, "created_at": _utc(e.created_at),
    }
    return json.dumps(body, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def event_hash(e: PaymentEvent) -> str:
    return hashlib.sha256((canonical(e) + e.prev_hash).encode("utf-8")).hexdigest()


def append_event(db, item: PaymentItem, event_type: str, from_state: str | None, to_state: str,
                 actor_name: str, actor_id: int | None, source: str, reason: str | None = None,
                 payload: dict | None = None) -> PaymentEvent:
    """Adds one event at the end of the chain. The caller commits."""
    db.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": CHAIN_LOCK})
    last = db.scalar(select(PaymentEvent.event_hash).order_by(PaymentEvent.id.desc()).limit(1))
    e = PaymentEvent(payment_item_id=item.id, run_id=item.run_id, event_type=event_type,
                     from_state=from_state, to_state=to_state, actor_id=actor_id, actor_name=actor_name,
                     source=source, reason=reason, payload={k: str(v) for k, v in (payload or {}).items()},
                     created_at=datetime.now(timezone.utc), prev_hash=last or GENESIS)
    e.event_hash = event_hash(e)
    db.add(e)
    db.flush()
    return e


def verify_chain(db) -> dict:
    """Walks the chain from the first event. Returns ok, the number checked and,
    if something was changed or removed, the first event where the chain breaks."""
    prev = GENESIS
    n = 0
    last: dict = {}
    for e in db.scalars(select(PaymentEvent).order_by(PaymentEvent.id)).yield_per(500):
        n += 1
        if e.prev_hash != prev:
            return {"ok": False, "checked": n, "broken_at": e.id, "why": "prev_hash does not match the event before"}
        if event_hash(e) != e.event_hash:
            return {"ok": False, "checked": n, "broken_at": e.id, "why": "the event was changed after it was written"}
        prev = e.event_hash
        last[e.payment_item_id] = e.to_state
    # an event cut off the end leaves the links intact, so each payment must also stand where its last event left it
    for item_id, status in db.execute(select(PaymentItem.id, PaymentItem.status).order_by(PaymentItem.created_at, PaymentItem.id)):
        if last.get(item_id) != status:
            return {"ok": False, "checked": n, "broken_at": None,
                    "why": f"payment {item_id} is {status} but its history ends at {last.get(item_id) or 'nothing'}"}
    return {"ok": True, "checked": n, "broken_at": None, "why": None}


def run_status(statuses: list[str]) -> str:
    """A run's status, worked out from its items."""
    if not statuses:
        return "draft"
    s = set(statuses)
    if s <= {"cancelled"}:
        return "cancelled"
    live = s - {"cancelled"}
    if live & {"exception", "failed", "returned"}:
        return "needs_attention"
    if live == {"confirmed"}:
        return "confirmed"
    if "confirmed" in live:
        return "partly_confirmed"
    if "sent" in live:
        return "sent"
    return "file_made"


def refresh_run(db, run_id) -> None:
    if not run_id:
        return
    run = db.get(PaymentRun, run_id)
    # a run without a bank file is a draft; after the file, its items decide
    if run is not None and run.batch_id is not None:
        run.status = run_status(list(db.scalars(select(PaymentItem.status).where(PaymentItem.run_id == run_id))))


def move(db, item_id, to_state: str, actor_name: str, actor_id: int | None, source: str,
         reason: str | None = None, payload: dict | None = None) -> PaymentItem:
    """The one way to change a payment's state. Locks the row first, so two
    requests can never apply the same move twice; the second one sees the new
    state and is refused."""
    item = db.scalar(select(PaymentItem).where(PaymentItem.id == item_id).with_for_update())
    if item is None:
        raise LookupError("Payment not found.")
    if (item.status, to_state) not in ALLOWED:
        raise PaymentStateError(f"A payment that is {item.status.replace('_', ' ')} cannot become {to_state.replace('_', ' ')}.")
    before = item.status
    now = datetime.now(timezone.utc)
    item.status = to_state
    if to_state == "sent":
        item.sent_at = now
    elif to_state == "confirmed":
        item.confirmed_at = now
    elif to_state in ("failed", "returned"):
        item.failed_at = now

    inv = db.scalar(select(Invoice).where(Invoice.id == item.invoice_id).with_for_update())
    if to_state == "confirmed":
        inv.paid_at = now
    elif to_state in RELEASED:
        # the money did not leave, or came back: the invoice is unpaid and can be planned again
        inv.paid_at = None
        if inv.payment_batch_id == item.batch_id:
            inv.payment_batch_id = None
        if inv.payment_run_id == item.run_id:
            inv.payment_run_id = None
    db.add(Correction(invoice_id=inv.id, field="payment", old_value=before, new_value=to_state,
                      reason=reason or source, corrected_by=actor_name, corrected_by_id=actor_id))
    append_event(db, item, f"payment_{to_state}", before, to_state, actor_name, actor_id, source, reason, payload)
    refresh_run(db, item.run_id)
    return item
