"""What a first-time visitor needs to know: which extractor reads the
invoices, and whether the demo batch is loaded. The demo button runs the
same seed script as `make seed`, inside this process, in a background thread."""
import logging
import threading

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import Actor, get_actor
from app.core.config import get_settings
from app.db.models import Document
from app.db.session import get_db

router = APIRouter(tags=["system"])
log = logging.getLogger(__name__)

# measured in EVALUATION.md on 40 real receipts from the SROIE benchmark:
# company, date and total all right
RECEIPTS = {"rules": 2, "gemini": 31, "of": 40}

_demo = {"state": "idle", "error": None}
_lock = threading.Lock()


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
    return {"extractor": extractor(), "receipts": RECEIPTS, "documents": docs,
            "demo": {"state": state, "error": _demo["error"]}}


def _load_demo():
    from fastapi.testclient import TestClient

    from app.main import app
    from scripts import seed_demo
    try:
        with TestClient(app, base_url="http://demo/api/v1") as client:
            seed_demo.main(client=client, api_key=get_settings().api_key)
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


@router.post("/demo/load", status_code=202)
def load_demo(_actor: Actor = Depends(get_actor)):
    if not start_demo():
        raise HTTPException(409, "The demo batch is already loading.")
    return {"state": "loading"}
