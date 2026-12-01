"""The public demo's daily reset: every visitor's changes are wiped and the
synthetic batch is loaded again. It runs only with DEMO_MODE on, because it
drops every table; the payment history's append-only trigger goes with them."""
import logging
import shutil
from pathlib import Path

from sqlalchemy import text

from app.core.config import get_settings

log = logging.getLogger(__name__)


def reset(engine=None) -> bool:
    s = get_settings()
    if not s.demo_mode:
        return False
    from alembic import command
    from alembic.config import Config

    from app.db.session import engine as default_engine
    eng = engine or default_engine
    with eng.begin() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
        c.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        c.execute(text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    cfg = Config(str(Path(__file__).resolve().parents[2] / "alembic.ini"))
    cfg.set_main_option("sqlalchemy.url", eng.url.render_as_string(hide_password=False))
    command.upgrade(cfg, "head")
    storage = Path(s.storage_dir)
    if storage.exists():
        for child in storage.iterdir():
            shutil.rmtree(child, ignore_errors=True) if child.is_dir() else child.unlink(missing_ok=True)
    from app.api.routers import system
    system.ensure_demo_users()
    # the files are read right here: this task holds the only worker slot, so queued ones would never start
    from app.workers.celery_app import celery
    was = celery.conf.task_always_eager
    celery.conf.task_always_eager = True
    try:
        system._load_demo()
    finally:
        celery.conf.task_always_eager = was
    log.info("public demo reset")
    return True
