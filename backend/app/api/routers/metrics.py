from fastapi import APIRouter, Depends
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.routers.payruns import payables
from app.db.models import Document, Invoice, LlmCall
from app.db.session import get_db

router = APIRouter(tags=["metrics"])


@router.get("/metrics/summary")
def summary(db: Session = Depends(get_db)):
    docs = dict(db.execute(select(Document.status, func.count()).group_by(Document.status)).all())
    invs = dict(db.execute(select(Invoice.status, func.count()).group_by(Invoice.status)).all())
    ledger_rows = invs.pop("ledger", 0)
    po_rows = invs.pop("po", 0)
    # Exclude in-flight documents from terminal success/failure rates
    in_flight = docs.get("queued", 0) + docs.get("processing", 0) + docs.get("finalizing", 0)
    terminal_total = sum(docs.values()) - in_flight
    denom = terminal_total if terminal_total > 0 else 1
    ok = docs.get("done", 0) + docs.get("needs_review", 0)
    page = db.execute(text("""
        SELECT source, count(*) n,
               percentile_cont(0.5) WITHIN GROUP (ORDER BY duration_ms) p50,
               percentile_cont(0.95) WITHIN GROUP (ORDER BY duration_ms) p95
        FROM pages WHERE status = 'done' AND duration_ms IS NOT NULL GROUP BY source""")).all()
    llm = db.execute(select(func.count(), func.coalesce(func.sum(LlmCall.cost), 0),
                            func.coalesce(func.sum(LlmCall.tokens_in + LlmCall.tokens_out), 0))
                     .where(LlmCall.cached.is_(False))).one()
    weeks = db.execute(text("""
        SELECT to_char(w, 'YYYY-MM-DD') AS week,
               count(*) FILTER (WHERE i.status = 'needs_review') AS needs_review,
               count(*) FILTER (WHERE i.status = 'auto_validated') AS auto_validated,
               count(*) FILTER (WHERE i.status = 'approved') AS approved
        FROM generate_series(date_trunc('week', now()) - interval '11 weeks', date_trunc('week', now()), interval '1 week') w
        LEFT JOIN invoices i ON i.created_at >= w AND i.created_at < w + interval '1 week'
        GROUP BY w ORDER BY w""")).mappings().all()
    took = db.execute(text("""
        SELECT CASE WHEN h < 1 THEN 'hour' WHEN h < 24 THEN 'day' WHEN h < 72 THEN 'three_days' WHEN h < 168 THEN 'week' ELSE 'longer' END AS key,
               count(*) AS n
        FROM (SELECT extract(epoch FROM approved_at - created_at) / 3600 AS h FROM invoices WHERE approved_at IS NOT NULL) x GROUP BY 1""")).all()
    took = {r.key: r.n for r in took}
    checks = db.execute(text("""
        SELECT rule_code, count(*) AS n, (array_agg(severity ORDER BY array_position(ARRAY['critical','error','warning','info'], severity::text)))[1] AS severity
        FROM validation_results GROUP BY rule_code ORDER BY n DESC, rule_code LIMIT 8""")).mappings().all()
    return {
        "weekly": [dict(r) for r in weeks],
        "approval_times": [{"key": k, "n": took.get(k, 0)} for k in ("hour", "day", "three_days", "week", "longer")],
        "top_checks": [dict(r) for r in checks],
        "documents": docs, "invoices": invs,
        "success_rate": round(ok / denom, 4), "failure_rate": round(docs.get("failed", 0) / denom, 4),
        "completed_with_errors_rate": round(docs.get("completed_with_errors", 0) / denom, 4),
        "needs_review": invs.get("needs_review", 0), "ledger_rows": ledger_rows, "po_rows": po_rows,
        "approved_unpaid": db.scalar(select(func.count()).select_from(Invoice).where(
            Invoice.status == "approved", Invoice.payment_batch_id.is_(None))),
        # the same count the Overdue group of What is due shows (duplicates and credit notes left out)
        "overdue": sum(1 for i in payables(None, db)["overdue"]["invoices"] if not i["duplicate_of"]),
        "page_timing_ms": {r.source: {"n": r.n, "p50": r.p50, "p95": r.p95} for r in page},
        "llm": {"calls": llm[0], "cost_usd": round(float(llm[1]), 5), "tokens": int(llm[2])},
    }
