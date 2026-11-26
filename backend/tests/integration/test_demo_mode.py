"""The public demo: role sign-in without a password, uploads and admin changes
off, a notice the app can show, and a reset that refuses to run outside it."""
import pytest

from app.core.config import get_settings
from app.pipeline import demo
from tests.integration.test_product import pdf, users_and_login  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("db_ready")


@pytest.fixture
def demo_on(monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_mode", True)


def test_demo_sign_in_by_role_needs_no_password(client, H, users_and_login):  # noqa: F811
    from scripts.create_user import ensure_user
    ensure_user("farhan", "Farhan Hossain", "approver", "a-password-nobody-is-told")  # the demo approver, if no test made it
    r = client.post("/api/v1/auth/demo", headers=H, json={"role": "approver"})
    assert r.status_code == 200 and r.json()["user"]["role"] == "approver" and r.json()["token"]
    assert client.post("/api/v1/auth/demo", headers=H, json={"role": "admin"}).status_code == 404


def test_demo_sign_in_is_off_without_demo_users(client, H, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_users", False)
    monkeypatch.setattr(get_settings(), "demo_mode", False)
    assert client.post("/api/v1/auth/demo", headers=H, json={"role": "clerk"}).status_code == 404


def test_the_demo_turns_off_uploads_and_admin_changes(client, H, tmp_path, demo_on):
    p, _ = pdf(tmp_path, 3300)
    with open(p, "rb") as f:
        r = client.post("/api/v1/documents", files=[("files", (p.name, f))], headers=H)
    assert r.status_code == 403 and "demo" in r.json()["detail"]
    for method, path, body in (("post", "/api/v1/users", {"username": "x", "name": "x", "role": "clerk", "password": "longenough1"}),
                               ("post", "/api/v1/approval-rules", {"name": "x"}),
                               ("post", "/api/v1/fx-rates", {"currency": "USD", "rate_to_bdt": "120", "rate_date": "2026-11-01"}),
                               ("post", "/api/v1/inbox/scan", None)):
        assert getattr(client, method)(path, headers=H, json=body).status_code == 403, path
    sysinfo = client.get("/api/v1/system", headers=H).json()
    assert sysinfo["demo_mode"] is True and sysinfo["uploads"] is False and sysinfo["demo_logins"] is True


def test_the_reset_refuses_to_run_outside_the_demo(monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_mode", False)
    assert demo.reset() is False
