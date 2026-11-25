"""payment items, an append-only payment event log, and paid meaning confirmed

Every invoice that is already in a bank file gets one payment item. An
invoice that was marked paid by the old button becomes a confirmed item with
source legacy_manual, so its history says how it got there; one that is only
in a file becomes file_created. Each item gets one event in the hash chain.
Payment runs marked paid become confirmed.

Revision ID: 0007
Revises: 0006
"""
import json
import uuid
from datetime import datetime, timezone

from alembic import op
from sqlalchemy import text

from app.db.models import PAYMENT_EVENTS_APPEND_ONLY, Base, PaymentEvent, PaymentItem
from app.pipeline.payment_state import GENESIS, end_to_end_id, event_hash

revision = "0007"
down_revision = "0006"
branch_labels = None
depends_on = None


def _legacy_items(conn):
    rows = conn.execute(text("""
        SELECT i.id, i.payment_batch_id, i.payment_run_id, i.total, i.currency, i.supplier_name, i.bank_account,
               i.paid_at, i.invoice_number, b.created_by, b.filename, b.created_at, r.paid_by
        FROM invoices i
        JOIN payment_batches b ON b.id = i.payment_batch_id
        LEFT JOIN payment_runs r ON r.id = i.payment_run_id
        WHERE NOT EXISTS (SELECT 1 FROM payment_items p WHERE p.invoice_id = i.id)
        ORDER BY b.created_at, i.id""")).all()
    prev = conn.execute(text("SELECT event_hash FROM payment_events ORDER BY id DESC LIMIT 1")).scalar() or GENESIS
    for r in rows:
        item_id = uuid.uuid4()
        paid = r.paid_at is not None
        status = "confirmed" if paid else "file_created"
        source = "legacy_manual" if paid else "legacy_file"
        conn.execute(text("""
            INSERT INTO payment_items (id, batch_id, run_id, invoice_id, end_to_end_id, amount, currency, creditor_name,
                                       creditor_account, status, source, created_by, sent_at, confirmed_at, created_at)
            VALUES (:id, :batch, :run, :inv, :e2e, :amount, :ccy, :name, :account, :status, :source, :by,
                    :sent, :confirmed, :created)"""),
            {"id": item_id, "batch": r.payment_batch_id, "run": r.payment_run_id, "inv": r.id, "e2e": end_to_end_id(item_id),
             "amount": abs(r.total) if r.total is not None else 0, "ccy": r.currency or "", "name": (r.supplier_name or "")[:140] or None,
             "account": r.bank_account, "status": status, "source": source, "by": r.created_by,
             "sent": r.paid_at, "confirmed": r.paid_at, "created": r.created_at})
        # the old file used the invoice number as its bank reference; keep it for matching statements
        e = PaymentEvent(payment_item_id=item_id, run_id=r.payment_run_id, event_type="legacy_import", from_state=None,
                         to_state=status, actor_id=None, actor_name=(r.paid_by or r.created_by or "migration")[:100],
                         source=source, reason="payment recorded before bank confirmation existed",
                         payload={"file": r.filename or "", "reference_in_file": (r.invoice_number or str(r.id))[:35]},
                         created_at=datetime.now(timezone.utc), prev_hash=prev)
        e.event_hash = event_hash(e)
        conn.execute(text("""
            INSERT INTO payment_events (payment_item_id, run_id, event_type, from_state, to_state, actor_id, actor_name,
                                        source, reason, payload, created_at, prev_hash, event_hash)
            VALUES (:item, :run, :type, NULL, :to, NULL, :actor, :source, :reason, CAST(:payload AS JSONB), :at, :prev, :hash)"""),
            {"item": item_id, "run": r.payment_run_id, "type": e.event_type, "to": status, "actor": e.actor_name,
             "source": source, "reason": e.reason, "payload": json.dumps(e.payload), "at": e.created_at,
             "prev": prev, "hash": e.event_hash})
        prev = e.event_hash


def upgrade():
    conn = op.get_bind()
    # 0001 builds every table from the current models, so on a new database these exist already
    Base.metadata.create_all(conn, tables=[PaymentItem.__table__, PaymentEvent.__table__])
    # the trigger that refuses UPDATE, DELETE and TRUNCATE (safe to run again)
    conn.execute(PAYMENT_EVENTS_APPEND_ONLY)
    _legacy_items(conn)
    op.execute("UPDATE payment_runs SET status = 'confirmed' WHERE status = 'paid'")


def downgrade():
    # the old code knows draft, file_made and paid; invoices keep their paid_at
    op.execute("UPDATE payment_runs SET status = 'paid' WHERE status = 'confirmed'")
    op.execute("UPDATE payment_runs SET status = 'file_made' WHERE status IN ('sent', 'partly_confirmed', 'needs_attention', 'cancelled')")
    op.execute("DROP TABLE IF EXISTS payment_events")
    op.execute("DROP FUNCTION IF EXISTS payment_events_append_only()")
    op.execute("DROP TABLE IF EXISTS payment_items")
