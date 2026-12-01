"""Health, readiness and Prometheus metrics, and the request middleware that
gives every request an id and records its route, status and latency."""
import hmac
import logging
import re
import time
import uuid

from fastapi import APIRouter, Header, HTTPException, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import text

from app.core import metrics
from app.core.config import get_settings
from app.core.logging import log as jlog
from app.core.logging import request_id
from app.db.session import engine

router = APIRouter()
logger = logging.getLogger("app.request")
SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


async def request_context(request: Request, call_next):
    given = request.headers.get("x-request-id") or ""
    rid = given if SAFE_ID.match(given) else uuid.uuid4().hex
    tok = request_id.set(rid)
    t0 = time.perf_counter()
    status = 500
    try:
        response = await call_next(request)
        status = response.status_code
        response.headers["X-Request-ID"] = rid
        return response
    finally:
        took = time.perf_counter() - t0
        route = getattr(request.scope.get("route"), "path", None) or "unmatched"  # the template, never the ids in the path
        if request.url.path.startswith("/api/v1/") and route.startswith("/") and not route.startswith("/api/v1"):
            route = "/api/v1" + route  # routers included with a prefix report their own path
        if route not in ("/metrics", "/health", "/ready"):
            metrics.inc("hk_http_requests_total", method=request.method, route=route, status=f"{status // 100}xx")
            metrics.observe("hk_http_request_duration_seconds", took, route=route)
            if status >= 500:
                jlog(logger, "request failed", method=request.method, route=route, status=status, duration_ms=int(took * 1000))
        request_id.reset(tok)


@router.get("/health")
def health():
    """Liveness: the process answers. It does not touch the database."""
    return {"status": "ok"}


@router.get("/ready")
def ready():
    """Readiness: the database answers and its schema is at the newest migration, and Redis answers when tasks run on workers."""
    checks = {}
    try:
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
            ver = c.execute(text("SELECT version_num FROM alembic_version")).scalar()
        from alembic.config import Config
        from alembic.script import ScriptDirectory
        from pathlib import Path
        ini = Path(__file__).resolve().parents[2] / "alembic.ini"
        head = ScriptDirectory.from_config(Config(str(ini))).get_current_head() if ini.exists() else ver
        checks["database"] = "ok" if ver == head else f"schema at {ver}, newest is {head}"
    except Exception as e:
        checks["database"] = f"down: {type(e).__name__}"
    if not get_settings().celery_eager:
        try:
            import redis
            redis.Redis.from_url(get_settings().redis_url, socket_timeout=2).ping()
            checks["redis"] = "ok"
        except Exception as e:
            checks["redis"] = f"down: {type(e).__name__}"
    ok = all(v == "ok" for v in checks.values())
    if not ok:
        raise HTTPException(503, {"status": "not ready", "checks": checks})
    return {"status": "ready", "checks": checks}


def _gauges() -> list[tuple[str, str, dict, float]]:
    g: list[tuple[str, str, dict, float]] = []
    q = {
        "hk_documents": ("documents by status", "SELECT status, count(*) FROM documents GROUP BY status"),
        "hk_invoices": ("invoices by status", "SELECT status, count(*) FROM invoices GROUP BY status"),
        "hk_payments": ("payments by state", "SELECT status, count(*) FROM payment_items GROUP BY status"),
        "hk_pages": ("pages read, by source", "SELECT coalesce(source, 'none'), count(*) FROM pages GROUP BY 1"),
    }
    # states that always appear, at zero when empty, so a dashboard shows a line rather than a gap
    known = {"hk_documents": ("queued", "processing", "done", "needs_review", "completed_with_errors", "failed"),
             "hk_invoices": ("needs_review", "auto_validated", "approved", "ledger"),
             "hk_payments": ("file_created", "sent", "confirmed", "failed", "returned", "exception", "cancelled"),
             "hk_pages": ("text_layer", "ocr")}
    with engine.connect() as c:
        for name, (help_, sql) in q.items():
            got = {str(k): float(n) for k, n in c.execute(text(sql))}
            for k in sorted(set(known[name]) | set(got)):
                g.append((name, help_, {"status" if name != "hk_pages" else "source": k}, got.get(k, 0.0)))
        one = lambda sql: float(c.execute(text(sql)).scalar() or 0)  # noqa: E731
        inv = one("SELECT count(*) FROM invoices")
        g.append(("hk_review_rate", "share of invoices waiting for or sent to review",
                  {}, one("SELECT count(*) FROM invoices WHERE status = 'needs_review'") / inv if inv else 0.0))
        g.append(("hk_dead_jobs", "background tasks that failed for good", {}, one("SELECT count(*) FROM failed_tasks")))
        g.append(("hk_job_retries", "retries recorded on jobs", {}, one("SELECT coalesce(sum(greatest(attempts - 1, 0)), 0) FROM jobs")))
        g.append(("hk_job_duration_seconds_avg", "mean job duration", {},
                  one("SELECT avg(extract(epoch FROM finished_at - started_at)) FROM jobs WHERE finished_at IS NOT NULL")))
        g.append(("hk_ocr_page_seconds_avg", "mean time to OCR one page", {},
                  one("SELECT avg(duration_ms) / 1000.0 FROM pages WHERE source = 'ocr'")))
        g.append(("hk_llm_calls", "model calls, cached or not", {"cached": "false"}, one("SELECT count(*) FROM llm_calls WHERE NOT cached")))
        g.append(("hk_llm_calls", "model calls, cached or not", {"cached": "true"}, one("SELECT count(*) FROM llm_calls WHERE cached")))
        g.append(("hk_llm_tokens", "model tokens", {"direction": "in"}, one("SELECT coalesce(sum(tokens_in), 0) FROM llm_calls")))
        g.append(("hk_llm_tokens", "model tokens", {"direction": "out"}, one("SELECT coalesce(sum(tokens_out), 0) FROM llm_calls")))
        g.append(("hk_llm_cost_usd", "model cost in US dollars", {}, one("SELECT coalesce(sum(cost), 0) FROM llm_calls")))
        calls = one("SELECT count(*) FROM llm_calls")
        g.append(("hk_llm_cache_hit_ratio", "share of model calls answered from cache", {},
                  one("SELECT count(*) FROM llm_calls WHERE cached") / calls if calls else 0.0))
        g.append(("hk_grounding_failures", "values the model gave that were not found on the page", {},
                  one("SELECT count(*) FROM extracted_fields WHERE value_raw IS NOT NULL AND NOT verified AND source = 'llm'")))
        g.append(("hk_reconciliation_exceptions", "payments the bank statement could not settle", {},
                  one("SELECT count(*) FROM payment_items WHERE status = 'exception'")))
    try:
        import redis
        r = redis.Redis.from_url(get_settings().redis_url, socket_timeout=1)
        for queue in ("ingest", "ocr", "extract", "index", "ocr_heavy"):
            g.append(("hk_queue_depth", "tasks waiting in a worker queue", {"queue": queue}, float(r.llen(queue))))
    except Exception:
        pass
    return g


@router.get("/metrics", response_class=PlainTextResponse)
def prometheus(authorization: str | None = Header(None)):
    token = get_settings().metrics_token
    if token:
        given = (authorization or "").removeprefix("Bearer ").strip()
        if not hmac.compare_digest(given.encode(), token.encode()):
            raise HTTPException(401, "Metrics need the scrape token.")
    return PlainTextResponse(metrics.render(_gauges()), media_type="text/plain; version=0.0.4")
