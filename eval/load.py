"""Read and decision load on a large ledger, in its own database.

    docker compose run --rm api python -m eval.load --invoices 5000 --label after

Fills docintel_load with synthetic invoices, payments and bank lines, then
times the busiest API routes with several callers at once and prints the
plans of the slowest queries. It never touches the app's own database. The
result goes to eval/out/load-<label>.json; a copy kept as evidence is in
docs/evidence."""
import argparse
import json
import os
import platform
import random
import statistics
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

BASE = os.environ.get("DATABASE_URL", "postgresql+psycopg://docintel:docintel@postgres:5432/docintel")
ROUTES = ["/review-queue?limit=200", "/payables", "/metrics/summary", "/reports/ageing", "/suppliers", "/reconciliation",
          "/payment-runs", "/search?q=widget", "/invoices?limit=100", "/documents"]
PLANS = {
    "review queue": "SELECT i.id, max(CASE v.severity WHEN 'critical' THEN 4 WHEN 'error' THEN 3 WHEN 'warning' THEN 2 ELSE 1 END) AS r "
                    "FROM invoices i LEFT JOIN validation_results v ON v.invoice_id = i.id WHERE i.status = 'needs_review' "
                    "GROUP BY i.id ORDER BY r DESC NULLS LAST, i.created_at LIMIT 200",
    "unpaid invoices": "SELECT i.id FROM invoices i JOIN documents d ON d.id = i.document_id WHERE (d.role IS NULL OR d.role = 'invoices') "
                       "AND i.paid_at IS NULL AND i.status IN ('approved','auto_validated','needs_review')",
    "duplicate findings": "SELECT invoice_id FROM validation_results WHERE rule_code IN ('DUP_INVOICE','DUP_CONFLICT','DUP_SUSPECTED') "
                          "AND related_invoice_id IS NOT NULL",
    "findings pointing at an invoice": "SELECT id FROM validation_results WHERE related_invoice_id = (SELECT id FROM invoices LIMIT 1)",
    "audit of one invoice": "SELECT id FROM corrections WHERE invoice_id = (SELECT id FROM invoices LIMIT 1) ORDER BY id",
}


def setup_db():
    from sqlalchemy import create_engine, text
    admin = create_engine(BASE, isolation_level="AUTOCOMMIT")
    with admin.connect() as c:
        c.execute(text("DROP DATABASE IF EXISTS docintel_load WITH (FORCE)"))
        c.execute(text("CREATE DATABASE docintel_load"))
    admin.dispose()
    os.environ["DATABASE_URL"] = BASE.rsplit("/", 1)[0] + "/docintel_load"
    os.environ.update(REQUIRE_LOGIN="false", LLM_PROVIDER="mock", CELERY_EAGER="true")
    from alembic import command
    from alembic.config import Config
    cfg = Config(str(Path(__file__).resolve().parents[1] / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", os.environ["DATABASE_URL"])
    command.upgrade(cfg, "head")


def drop_db():
    from sqlalchemy import create_engine, text
    from app.db.session import engine
    engine.dispose()
    with create_engine(BASE, isolation_level="AUTOCOMMIT").connect() as c:
        c.execute(text("DROP DATABASE IF EXISTS docintel_load WITH (FORCE)"))


def fill(n: int):
    from app.db.models import (BankStatement, BankStatementLine, Correction, Document, Invoice, LineItem, PaymentBatch, PaymentItem,
                               PaymentRun, ValidationResult)
    from app.db.session import SessionLocal
    from app.pipeline import payment_state
    rng = random.Random(7)
    today = date.today()
    with SessionLocal() as db:
        ids, parents, rest = [], [], []
        for k in range(n):
            supplier = f"supplier {rng.randrange(max(n // 25, 5))}"
            status = rng.choices(("needs_review", "auto_validated", "approved"), (15, 25, 60))[0]
            made = datetime.now(timezone.utc) - timedelta(days=rng.randrange(300))
            doc = Document(id=uuid.uuid4(), sha256=uuid.uuid4().hex * 2, filename=f"load{k}.pdf", mime="application/pdf", size_bytes=1,
                           storage_key=f"load{k}", kind="pdf", status="done", page_count=1, pages_done=1, created_at=made)
            inv = Invoice(id=uuid.uuid4(), document_id=doc.id, page_start=1, page_end=1, status=status, invoice_number=f"L-{k}",
                          invoice_number_norm=f"L{k}", invoice_date=made.date(), due_date=made.date() + timedelta(days=30),
                          supplier_name=supplier.title(), supplier_norm=supplier, currency=rng.choice(("BDT", "EUR", "USD")),
                          total=Decimal(rng.randrange(1000, 9_000_000)) / 100, created_at=made,
                          approved_at=made + timedelta(hours=rng.randrange(1, 200)) if status == "approved" else None,
                          approved_by="api" if status == "approved" else None)
            parents += [doc, inv]
            rest.extend(LineItem(invoice_id=inv.id, idx=j, description="Blue widget", quantity=1, unit_price=1, amount=1) for j in range(3))
            rest.extend(ValidationResult(invoice_id=inv.id, rule_code=rng.choice(("NEW_SUPPLIER", "SUM_MISMATCH", "OPT_MISSING")),
                                        severity=rng.choice(("info", "warning", "error")), message="load") for _ in range(2))
            rest.append(Correction(invoice_id=inv.id, field="note", new_value="load", corrected_by="api"))
            if status == "approved":
                ids.append(inv)
        db.add_all(parents)
        db.flush()
        db.add_all(rest)
        db.flush()
        stmt = BankStatement(filename="load.csv", format="csv", sha256="0" * 64, lines_in_file=0)
        db.add(stmt)
        db.flush()
        paid = ids[: len(ids) // 2]
        for start in range(0, len(paid), 25):
            group = paid[start:start + 25]
            batch = PaymentBatch(id=uuid.uuid4(), created_by="api", format="csv", invoice_count=len(group), totals={}, filename="l.csv", content="")
            run = PaymentRun(id=uuid.uuid4(), name=f"Run {start}", planned_date=today, status="sent", created_by="api", batch_id=batch.id)
            db.add_all([batch, run])
            db.flush()
            for j, inv in enumerate(group):
                iid = uuid.uuid4()
                state = "confirmed" if j % 3 else "sent"
                item = PaymentItem(id=iid, batch_id=batch.id, run_id=run.id, invoice_id=inv.id, end_to_end_id=payment_state.end_to_end_id(iid),
                                   amount=inv.total, currency=inv.currency, creditor_name=inv.supplier_name, status=state, created_by="api",
                                   sent_at=datetime.now(timezone.utc))
                inv.payment_batch_id, inv.payment_run_id = batch.id, run.id
                if state == "confirmed":
                    inv.paid_at = datetime.now(timezone.utc)
                db.add(item)
                db.flush()
                db.add(BankStatementLine(statement_id=stmt.id, fingerprint=uuid.uuid4().hex * 2, booking_date=today, amount=-inv.total,
                                         currency=inv.currency, end_to_end_id=item.end_to_end_id, status="confirmed" if state == "confirmed" else "exception",
                                         payment_item_ids=[str(iid)], tier="1", evidence={}))
        db.commit()


def timed(client, h, path: str, calls: int, callers: int) -> dict:
    def one(_):
        t0 = time.perf_counter()
        r = client.get("/api/v1" + path, headers=h)
        return (time.perf_counter() - t0) * 1000, r.status_code
    one(0)  # warm
    with ThreadPoolExecutor(callers) as ex:
        got = list(ex.map(one, range(calls)))
    ms = sorted(g[0] for g in got)
    return {"p50_ms": round(statistics.median(ms), 1), "p95_ms": round(ms[int(len(ms) * 0.95) - 1], 1), "max_ms": round(ms[-1], 1),
            "errors": sum(g[1] != 200 for g in got)}


def query_count(client, h, path: str) -> int:
    from sqlalchemy import event

    from app.db.session import engine
    n = [0]

    def count(*_a):
        n[0] += 1
    event.listen(engine, "before_cursor_execute", count)
    client.get("/api/v1" + path, headers=h)
    event.remove(engine, "before_cursor_execute", count)
    return n[0]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--invoices", type=int, default=5000)
    ap.add_argument("--calls", type=int, default=20)
    ap.add_argument("--callers", type=int, default=4)
    ap.add_argument("--label", default="run")
    a = ap.parse_args()
    setup_db()
    try:
        from fastapi.testclient import TestClient
        from sqlalchemy import text

        from app.core.config import get_settings
        from app.core.ratelimit import limiter
        from app.db.session import engine
        from app.main import app
        limiter.enabled = False
        import logging
        logging.getLogger().setLevel(logging.WARNING)
        t0 = time.perf_counter()
        fill(a.invoices)
        with engine.connect().execution_options(isolation_level="AUTOCOMMIT") as c:
            c.execute(text("ANALYZE"))
        print(f"filled {a.invoices} invoices in {time.perf_counter() - t0:.0f}s", flush=True)
        client, h = TestClient(app), {"X-API-Key": get_settings().api_key}
        out = {"label": a.label, "when": datetime.now(timezone.utc).isoformat(timespec="seconds"), "invoices": a.invoices,
               "calls": a.calls, "callers": a.callers, "machine": f"{platform.machine()}, {os.cpu_count()} CPUs in the container",
               "python": platform.python_version(), "routes": {}, "plans": {}}
        for path in ROUTES:
            r = {"queries": query_count(client, h, path), **timed(client, h, path, a.calls, a.callers)}
            out["routes"][path] = r
            print(f"{path:28} {r}", flush=True)
        with engine.connect() as c:
            for name, sql in PLANS.items():
                out["plans"][name] = [r[0] for r in c.execute(text("EXPLAIN (ANALYZE, BUFFERS) " + sql))]
                print(name, out["plans"][name][-1], out["plans"][name][0][:110], flush=True)
        p = Path("eval/out")
        p.mkdir(parents=True, exist_ok=True)
        (p / f"load-{a.label}.json").write_text(json.dumps(out, indent=1))
    finally:
        drop_db()


if __name__ == "__main__":
    main()
