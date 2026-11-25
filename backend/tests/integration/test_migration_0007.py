"""Migration 0007 up and down: from an empty database, and from the schema
of 0006 with old data in it, including a run marked paid by the old button.
No row may be lost either way."""
import os
import subprocess
import uuid
from pathlib import Path

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.pipeline import payment_state

BACKEND = Path(__file__).resolve().parents[2]
BASE = os.environ["DATABASE_URL"].rsplit("/", 1)[0]
NAME = "docintel_migration_test"


def _alembic(*args):
    env = {**os.environ, "DATABASE_URL": f"{BASE}/{NAME}"}
    r = subprocess.run(["alembic", *args], cwd=BACKEND, env=env, capture_output=True, text=True)
    assert r.returncode == 0, r.stderr[-2000:]


def _fresh():
    admin = create_engine(f"{BASE}/postgres", isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text(f"DROP DATABASE IF EXISTS {NAME} WITH (FORCE)"))
        c.execute(text(f"CREATE DATABASE {NAME}"))
    admin.dispose()
    return create_engine(f"{BASE}/{NAME}")


def _tables(c):
    return set(c.execute(text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")).scalars())


def _old_data(c) -> dict:
    """A document with two invoices: one in a run the old button marked paid,
    one in a run whose bank file was made but not marked."""
    doc, paid_inv, filed_inv = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    b1, b2, run1, run2 = uuid.uuid4(), uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    c.execute(text("""INSERT INTO documents (id, sha256, filename, mime, size_bytes, storage_key, kind, status, page_count,
                      pages_done, pages_failed) VALUES (:d, 'x', 'old.pdf', 'application/pdf', 1, 'k', 'pdf', 'done', 1, 1, 0)"""), {"d": doc})
    for b, name in ((b1, "payments-old-1.xml"), (b2, "payments-old-2.xml")):
        c.execute(text("""INSERT INTO payment_batches (id, created_by, format, invoice_count, totals, filename, content)
                          VALUES (:b, 'Farhan Hossain', 'pain001', 1, '{}', :n, '<xml/>')"""), {"b": b, "n": name})
    c.execute(text("""INSERT INTO payment_runs (id, name, planned_date, status, created_by, batch_id, paid_by, paid_at)
                      VALUES (:r, 'Old paid run', '2026-11-01', 'paid', 'Nadia Rahman', :b, 'Farhan Hossain', now())"""), {"r": run1, "b": b1})
    c.execute(text("""INSERT INTO payment_runs (id, name, planned_date, status, created_by, batch_id)
                      VALUES (:r, 'Old filed run', '2026-11-02', 'file_made', 'Nadia Rahman', :b)"""), {"r": run2, "b": b2})
    for inv, b, run, paid, number in ((paid_inv, b1, run1, True, "INV-OLD-1"), (filed_inv, b2, run2, False, "INV-OLD-2")):
        c.execute(text(f"""INSERT INTO invoices (id, document_id, status, doc_type, invoice_number, supplier_name, currency, total,
                           bank_account, payment_batch_id, payment_run_id, paid_at, version)
                           VALUES (:i, :d, 'approved', 'invoice', :n, 'Old Supplier Ltd', 'EUR', 1250.5, 'DE89370400440532013000',
                                   :b, :r, {"now()" if paid else "NULL"}, 1)"""), {"i": inv, "d": doc, "n": number, "b": b, "r": run})
    return {"paid": paid_inv, "filed": filed_inv, "run1": run1, "run2": run2}


def test_0007_up_and_down_from_an_empty_database():
    eng = _fresh()
    _alembic("upgrade", "head")
    with eng.connect() as c:
        assert {"payment_items", "payment_events"} <= _tables(c)
        assert c.execute(text("SELECT count(*) FROM pg_trigger WHERE tgname = 'payment_events_no_change'")).scalar() == 1
    _alembic("downgrade", "0006")
    with eng.connect() as c:
        assert not {"payment_items", "payment_events"} & _tables(c)
    _alembic("upgrade", "head")
    eng.dispose()


def test_0007_moves_old_paid_runs_to_confirmed_items_and_back():
    eng = _fresh()
    _alembic("upgrade", "head")
    _alembic("downgrade", "0006")
    with eng.begin() as c:
        ids = _old_data(c)

    _alembic("upgrade", "head")
    with eng.connect() as c:
        items = {r.invoice_id: r for r in c.execute(text("SELECT * FROM payment_items"))}
        assert items[ids["paid"]].status == "confirmed" and items[ids["paid"]].source == "legacy_manual"
        assert items[ids["filed"]].status == "file_created" and items[ids["filed"]].source == "legacy_file"
        assert all(len(i.end_to_end_id) <= 35 and i.end_to_end_id.isalnum() for i in items.values())
        runs = dict(c.execute(text("SELECT id, status FROM payment_runs")).all())
        assert runs[ids["run1"]] == "confirmed" and runs[ids["run2"]] == "file_made"
        events = c.execute(text("SELECT event_type, payload FROM payment_events ORDER BY id")).all()
        assert [e.event_type for e in events] == ["legacy_import", "legacy_import"]
        assert {e.payload["reference_in_file"] for e in events} == {"INV-OLD-1", "INV-OLD-2"}
    with Session(eng) as db:
        assert payment_state.verify_chain(db) == {"ok": True, "checked": 2, "broken_at": None, "why": None}

    _alembic("downgrade", "0006")
    with eng.connect() as c:
        runs = dict(c.execute(text("SELECT id, status FROM payment_runs")).all())
        assert runs[ids["run1"]] == "paid" and runs[ids["run2"]] == "file_made"
        paid = c.execute(text("SELECT paid_at FROM invoices WHERE id = :i"), {"i": ids["paid"]}).scalar()
        assert paid is not None
        assert c.execute(text("SELECT count(*) FROM invoices")).scalar() == 2

    _alembic("upgrade", "head")
    with eng.connect() as c:
        assert c.execute(text("SELECT count(*) FROM payment_items")).scalar() == 2
    eng.dispose()
