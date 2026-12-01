import logging
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.middleware import SlowAPIMiddleware
from sqlalchemy import text

from app.api.deps import get_actor, require_key
from app.api import observe
from app.api.routers import auth as auth_router
from app.api.routers import (
    ask, bank, documents, exports, invoices, metrics, notes, payment_items, payments, payruns, procurement, reconcile, reports, search, suppliers, system,
    users,
)
from app.core.config import get_settings
from app.core.logging import setup_logging
from app.core.ratelimit import limiter
from app.db.session import engine

setup_logging()
s = get_settings()
if s.app_env == "production" and s.production_problems():
    # refuse to start rather than run in production with local secrets
    raise RuntimeError("Not starting: " + "; ".join(s.production_problems()))


@asynccontextmanager
async def lifespan(_app):
    try:
        system.ensure_demo_users()
        if s.demo_mode:
            system.start_demo()  # a new public demo shows its samples at once; loading twice adds nothing
    except Exception:  # a database that is not ready yet must not stop the API from starting
        logging.getLogger(__name__).exception("could not create the demo reviewers")
    yield


app = FastAPI(title="Hisab Kitab", version="1.0.0", docs_url="/docs", lifespan=lifespan)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)
app.add_middleware(SlowAPIMiddleware)
app.add_middleware(CORSMiddleware, allow_origins=s.cors_list, allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE"],
                   allow_headers=["Authorization", "Content-Type", "X-API-Key"],
                   expose_headers=["Content-Disposition", "X-Vouchers", "X-Skipped"])


app.middleware("http")(observe.request_context)
app.include_router(observe.router)


@app.middleware("http")
async def security_headers(request, call_next):
    """The API serves JSON, page images and files: nothing in it should run
    scripts, be framed or leak the URL in a Referer."""
    r = await call_next(request)
    r.headers.setdefault("X-Content-Type-Options", "nosniff")
    r.headers.setdefault("Referrer-Policy", "no-referrer")
    r.headers.setdefault("X-Frame-Options", "DENY")
    if not request.url.path.startswith(("/docs", "/openapi.json")):  # the API docs page loads its own scripts
        r.headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
    return r


# the web server needs the API key for everything; sign-in and the status the sign-in page shows need nothing more
for r in (auth_router.router, system.router):
    app.include_router(r, prefix="/api/v1", dependencies=[Depends(require_key)])
# every other route, reading included, also needs a signed-in reviewer
for r in (documents.router, invoices.router, search.router, reconcile.router, metrics.router, payments.router,
          suppliers.router, payruns.router, payment_items.router, bank.router, reports.router, procurement.router, exports.router, notes.router, users.router, ask.router):
    app.include_router(r, prefix="/api/v1", dependencies=[Depends(require_key), Depends(get_actor)])


@app.get("/api/v1/health")
def health():
    with engine.connect() as c:
        c.execute(text("SELECT 1"))
    return {"status": "ok"}

