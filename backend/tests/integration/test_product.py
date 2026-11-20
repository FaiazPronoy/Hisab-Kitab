"""The parts that make the reviewed engine a complete accounts payable
product: the first-run screen, suppliers, Bangladeshi invoices, what is due,
payment runs, exports, notes, people and the inbox."""
import threading

import pytest

pytestmark = pytest.mark.usefixtures("db_ready")


def test_system_says_which_extractor_reads_the_invoices(client, H):
    r = client.get("/api/v1/system", headers=H).json()
    assert r["extractor"] == {"name": "rules", "model": None}
    assert r["receipts"] == {"rules": 2, "gemini": 31, "of": 40}
    assert isinstance(r["documents"], int)
    assert r["demo"]["state"] in ("idle", "loaded")


def test_demo_button_starts_one_load_at_a_time(client, H, monkeypatch):
    from app.api.routers import system
    release = threading.Event()
    ran = []

    def fake():
        ran.append(1)
        release.wait(5)
        system._demo.update(state="loaded", error=None)

    monkeypatch.setattr(system, "_load_demo", fake)
    monkeypatch.setitem(system._demo, "state", "idle")
    assert client.post("/api/v1/demo/load", headers=H).status_code == 202
    assert client.get("/api/v1/system", headers=H).json()["demo"]["state"] == "loading"
    assert client.post("/api/v1/demo/load", headers=H).status_code == 409
    release.set()
    for _ in range(50):
        if system._demo["state"] == "loaded":
            break
        threading.Event().wait(0.05)
    assert ran == [1]

