"""The parts that make the reviewed engine a complete accounts payable
product: the first-run screen, suppliers, Bangladeshi invoices, what is due,
payment runs, exports, notes, people and the inbox."""
import random
import threading
from pathlib import Path

import pytest
from faker import Faker

from eval import generator

pytestmark = pytest.mark.usefixtures("db_ready")


def pdf(tmp_path: Path, seed: int, **over) -> tuple[Path, dict]:
    rng = random.Random(seed)
    inv = generator.make(Faker("en_GB"), rng, seed, over.pop("layout", "classic"))
    inv.update(over)
    p = tmp_path / f"p{seed}.pdf"
    generator.render(inv, p)
    return p, inv


def up(client, H, path):
    with open(path, "rb") as f:
        return client.post("/api/v1/documents", files=[("files", (path.name, f))], headers=H).json()[0]


def invoice(client, H, doc_id):
    d = client.get(f"/api/v1/documents/{doc_id}", headers=H).json()
    return client.get(f"/api/v1/invoices/{d['invoices'][0]['id']}", headers=H).json()


def approve(client, H, inv):
    if inv["status"] != "approved":
        assert client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=H, json={}).status_code == 200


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


def test_supplier_file_shows_bank_history_and_usual_amounts(client, H, tmp_path):
    rng = random.Random(71)
    name, iban = "Padma Stationers Ltd", generator.iban(rng)
    for k in range(3):
        p, _ = pdf(tmp_path, 700 + k, supplier_name=name, iban=iban, currency="GBP")
        approve(client, H, invoice(client, H, up(client, H, p)["document_id"]))
    new_iban = generator.iban(rng)
    p, _ = pdf(tmp_path, 710, supplier_name=name, iban=new_iban, currency="GBP")
    changed = invoice(client, H, up(client, H, p)["document_id"])
    assert "BANK_CHANGED" in {f["rule_code"] for f in changed["findings_list"]}

    rows = client.get("/api/v1/suppliers?q=padma", headers=H).json()
    assert len(rows) == 1
    row = rows[0]
    assert row["name"] == name and row["invoices"] == 4 and row["bank_changed"] and row["to_review"] == 1
    # suppliers with changed bank details are listed before the rest
    flags = [s["bank_changed"] for s in client.get("/api/v1/suppliers", headers=H).json()]
    assert flags == sorted(flags, reverse=True)

    s = client.get(f"/api/v1/suppliers/{row['key']}", headers=H).json()
    banks = {b["account"]: b for b in s["bank_accounts"]}
    assert banks[iban.replace(" ", "")]["status"] == "approved"
    assert banks[iban.replace(" ", "")]["approved_invoices"] == 3
    assert banks[new_iban.replace(" ", "")]["status"] == "changed"
    assert s["currencies"] == ["GBP"]
    assert s["usual_amounts"][0]["invoices"] == 3 and s["usual_amounts"][0]["currency"] == "GBP"
    assert len(s["invoices"]) == 4
    assert client.get("/api/v1/suppliers/no-such-supplier", headers=H).status_code == 404


def test_supplier_file_lists_learned_labels(client, H, tmp_path):
    from app.db.models import SupplierLabel
    from app.db.session import SessionLocal
    p, inv = pdf(tmp_path, 720, supplier_name="Meghna Paper Mills Ltd")
    got = invoice(client, H, up(client, H, p)["document_id"])
    key = client.get("/api/v1/suppliers?q=meghna", headers=H).json()[0]["key"]
    with SessionLocal() as db:
        db.add(SupplierLabel(supplier_norm=key, field="invoice_number", label="Bill ref", hits=2, learned_from=None))
        db.commit()
    s = client.get(f"/api/v1/suppliers/{key}", headers=H).json()
    assert {"field": "invoice_number", "label": "Bill ref", "hits": 2} in s["labels"]
    assert got["supplier_name"] == "Meghna Paper Mills Ltd"


def test_demo_reviewers_are_created_only_on_an_empty_users_table(client, H):
    from sqlalchemy import delete, select

    from app.api.routers.system import ensure_demo_users
    from app.db.models import User
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        saved = [(u.username, u.name, u.role, u.password_hash) for u in db.scalars(select(User))]
        db.execute(delete(User))
        db.commit()
    try:
        assert ensure_demo_users() is True
        assert ensure_demo_users() is False
        r = client.post("/api/v1/auth/login", headers=H, json={"username": "farhan", "password": "demo-approver"})
        assert r.status_code == 200 and r.json()["user"]["role"] == "approver"
    finally:
        with SessionLocal() as db:
            db.execute(delete(User))
            for username, name, role, ph in saved:
                db.add(User(username=username, name=name, role=role, password_hash=ph))
            db.commit()
