"""Health, readiness, request ids, security headers and the Prometheus metrics."""
import logging

import pytest
from alembic.config import Config
from alembic.script import ScriptDirectory
from sqlalchemy import text

from app.core import logging as hk_logging
from app.db.session import SessionLocal

pytestmark = pytest.mark.usefixtures("db_ready")


def test_health_ready_and_headers(client, H):
    assert client.get("/health").json() == {"status": "ok"}
    head = ScriptDirectory.from_config(Config("alembic.ini")).get_current_head()
    with SessionLocal() as db:  # the test database is built from the models, so record it as migrated
        db.execute(text("CREATE TABLE IF NOT EXISTS alembic_version (version_num varchar(32) PRIMARY KEY)"))
        db.execute(text("DELETE FROM alembic_version"))
        db.execute(text("INSERT INTO alembic_version VALUES ('0001')"))
        db.commit()
        stale = client.get("/ready")
        assert stale.status_code == 503 and "0001" in stale.json()["detail"]["checks"]["database"]
        db.execute(text("UPDATE alembic_version SET version_num = :v"), {"v": head})
        db.commit()
    r = client.get("/ready")
    assert r.status_code == 200 and r.json()["checks"]["database"] == "ok"
    r = client.get("/api/v1/invoices?limit=1", headers={**H, "X-Request-ID": "abc-123"})
    assert r.headers["X-Request-ID"] == "abc-123"
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Frame-Options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["Content-Security-Policy"]
    # an id with characters that could break a log line is replaced
    assert client.get("/health", headers={"X-Request-ID": "bad id\n"}).headers["X-Request-ID"] != "bad id\n"


def test_metrics_show_routes_not_ids(client, H):
    client.get("/api/v1/invoices/00000000-0000-0000-0000-000000000000", headers=H)
    text = client.get("/metrics").text
    assert 'hk_http_requests_total{method="GET",route="/api/v1/invoices/{invoice_id}",status="4xx"}' in text
    assert "00000000-0000" not in text
    for name in ("hk_http_request_duration_seconds_bucket", "hk_invoices", "hk_review_rate", "hk_llm_cache_hit_ratio",
                 "hk_grounding_failures", "hk_reconciliation_exceptions", "hk_dead_jobs"):
        assert name in text


def test_metrics_token_when_set(client, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "metrics_token", "scrape-me")
    assert client.get("/metrics").status_code == 401
    assert client.get("/metrics", headers={"Authorization": "Bearer scrape-me"}).status_code == 200


def test_log_lines_carry_the_request_id_and_drop_content():
    rec = logging.LogRecord("x", logging.INFO, "", 0, "page read", None, None)
    rec.ctx = {"document_id": "d1", "text": "IBAN GB33 secret", "status": "ok"}
    tok = hk_logging.request_id.set("req-9")
    try:
        line = hk_logging.JsonFormatter().format(rec)
    finally:
        hk_logging.request_id.reset(tok)
    assert '"request_id": "req-9"' in line and '"document_id": "d1"' in line and "GB33" not in line


def test_sign_in_tries_are_limited(client, H, monkeypatch):
    from app.core.config import get_settings
    monkeypatch.setattr(get_settings(), "login_rate_limit", "3/minute")
    codes = [client.post("/api/v1/auth/login", headers={**H, "X-Client-IP": "203.0.113.9"},
                         json={"username": "nobody", "password": "wrong"}).status_code for _ in range(5)]
    assert codes[:3] == [401, 401, 401] and codes[3:] == [429, 429]


def test_one_account_is_locked_whatever_address_the_guesses_come_from(client, H, db_ready):
    from scripts.create_user import ensure_user
    ensure_user("lockme", "Lock Me", "approver", "right-password")

    def sign_in(n, password, who="lockme"):
        return client.post("/api/v1/auth/login", headers={**H, "X-Client-IP": f"198.51.100.{n}"},
                           json={"username": who, "password": password}).status_code

    # a right password gives the tries back
    assert [sign_in(n, "wrong") for n in range(9)] == [401] * 9
    assert sign_in(50, "right-password") == 200
    assert [sign_in(n, "wrong") for n in range(12)] == [401] * 10 + [429] * 2
    assert sign_in(60, "right-password") == 429
    # a name nobody has is locked the same way, and other people are not touched
    assert [sign_in(n, "wrong", "no-such-person") for n in range(11)] == [401] * 10 + [429]
    ensure_user("other", "Other", "clerk", "other-password")
    assert sign_in(70, "other-password", "other") == 200


def test_a_borrowed_session_cannot_guess_the_password_without_end(client, H, db_ready):
    from scripts.create_user import ensure_user
    ensure_user("borrowed", "Borrowed", "clerk", "right-password")
    r = client.post("/api/v1/auth/login", headers=H, json={"username": "borrowed", "password": "right-password"})
    me = {**H, "Authorization": f"Bearer {r.json()['token']}"}
    codes = [client.post("/api/v1/auth/password", headers=me, json={"current": "wrong", "new": "another-password"}).status_code for _ in range(12)]
    assert codes == [403] * 10 + [429] * 2
