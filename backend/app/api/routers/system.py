"""What a first-time visitor needs to know: which extractor reads the
invoices, and whether the demo batch is loaded. The demo button runs the
same seed script as `make seed`, inside this process, in a background thread."""
import logging
import secrets
import threading

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import Actor, get_actor, not_in_demo
from app.core.config import get_settings
from app.db.models import Document
from app.db.session import get_db

router = APIRouter(tags=["system"])
log = logging.getLogger(__name__)

# measured in EVALUATION.md on 40 real receipts from the SROIE benchmark:
# company, date and total all right
RECEIPTS = {"rules": 3, "gemini": 31, "of": 40}

_demo = {"state": "idle", "error": None}
_lock = threading.Lock()


DEMO_PEOPLE = [("nadia", "Nadia Rahman", "clerk", "demo-clerk"), ("farhan", "Farhan Hossain", "approver", "demo-approver")]


def ensure_demo_users() -> bool:
    """On an empty users table, add the demo clerk and approver. Returns True if it added them."""
    from app.core.auth import hash_password
    from app.db.models import User
    from app.db.session import SessionLocal
    if not (get_settings().demo_users or get_settings().demo_mode):
        return False
    with SessionLocal() as db:
        if db.scalar(select(func.count()).select_from(User)):
            return False
        for username, name, role, pw in DEMO_PEOPLE:
            if get_settings().demo_mode:
                pw = secrets.token_urlsafe(32)  # the public demo signs in by role, never by a known password
            db.add(User(username=username, name=name, role=role, password_hash=hash_password(pw), is_admin=role == "approver"))
        db.commit()
    return True


def extractor() -> dict:
    s = get_settings()
    if s.llm_provider == "gemini" and s.gemini_api_key:
        return {"name": "gemini", "model": s.llm_model}
    return {"name": "rules", "model": None}


@router.get("/system")
def system(db: Session = Depends(get_db)):
    docs = db.scalar(select(func.count()).select_from(Document))
    loaded = db.scalar(select(func.count()).select_from(Document).where(Document.filename == "three_invoices.pdf")) > 0
    state = "loaded" if loaded and _demo["state"] != "loading" else _demo["state"]
    from app.pipeline.inbox import mailbox_ready
    from app.pipeline.extract.providers import breaker
    s = get_settings()
    return {"extractor": extractor(), "receipts": RECEIPTS, "documents": docs,
            "demo": {"state": state, "error": _demo["error"]},
            "inbox": {"folder": bool(s.inbox_dir), "mailbox": mailbox_ready()},
            "demo_mode": s.demo_mode, "demo_logins": s.demo_mode or s.demo_users, "uploads": (not s.demo_mode) or s.demo_uploads,
            "demo_reset_hours": s.demo_reset_hours if s.demo_mode else None,
            "model": {"provider": s.llm_provider, **breaker.state()} if s.llm_provider != "mock" else {"provider": "mock", "state": "closed"}}


@router.post("/inbox/scan", dependencies=[Depends(not_in_demo)])
def scan_inbox(db: Session = Depends(get_db), _actor: Actor = Depends(get_actor)):
    """Reads the watched folder and the mailbox now instead of waiting for the next minute."""
    from app.pipeline import inbox
    if not get_settings().inbox_dir and not inbox.mailbox_ready():
        raise HTTPException(409, "No inbox folder or mailbox is set up. Set INBOX_DIR, or IMAP_HOST, IMAP_USER and IMAP_PASSWORD.")
    return {"folder": inbox.scan_folder(db), "mail": inbox.fetch_mail(db)}


def _load_demo():
    try:
        from scripts import seed_demo
        seed_demo.main()
        _demo.update(state="loaded", error=None)
    except Exception as e:  # shown on the welcome screen; the app keeps running
        log.exception("demo load failed")
        _demo.update(state="failed", error=str(e)[:300])


def start_demo(run=None) -> bool:
    run = run or _load_demo
    with _lock:
        if _demo["state"] == "loading":
            return False
        _demo.update(state="loading", error=None)
    threading.Thread(target=run, name="demo-load", daemon=True).start()
    return True


@router.post("/demo/load", status_code=202, dependencies=[Depends(not_in_demo)])
def load_demo(_actor: Actor = Depends(get_actor)):
    """Synthetic invoices for trying the app. Never into a real company's books."""
    if not get_settings().demo_users or get_settings().app_env == "production":
        raise HTTPException(403, "The demo batch is off on this installation.")
    if not start_demo():
        raise HTTPException(409, "The demo batch is already loading.")
    return {"state": "loading"}
