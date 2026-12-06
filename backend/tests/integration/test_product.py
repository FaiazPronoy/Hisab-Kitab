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


@pytest.fixture
def users_and_login(client, H):
    """Headers of a signed-in clerk and approver, with login required for the test."""
    from app.core.config import get_settings
    from scripts.create_user import ensure_user
    ensure_user("clerk1", "Clara Clerk", "clerk", "pw-clerk")
    ensure_user("boss1", "Bilal Boss", "approver", "pw-boss")
    s = get_settings()
    s.require_login = True

    def sign(user, pw):
        r = client.post("/api/v1/auth/login", headers=H, json={"username": user, "password": pw})
        return {**H, "Authorization": f"Bearer {r.json()['token']}"}
    yield sign("clerk1", "pw-clerk"), sign("boss1", "pw-boss")
    s.require_login = False


def approve(client, H, inv):
    if inv["status"] != "approved":
        assert client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=H, json={}).status_code == 200


def test_system_says_which_extractor_reads_the_invoices(client, H):
    r = client.get("/api/v1/system", headers=H).json()
    assert r["extractor"] == {"name": "rules", "model": None}
    assert r["receipts"] == {"rules": 3, "gemini": 31, "of": 40}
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


def _approved(client, H, tmp_path, seed, **over):
    p, _ = pdf(tmp_path, seed, **over)
    inv = invoice(client, H, up(client, H, p)["document_id"])
    approve(client, H, inv)
    return client.get(f"/api/v1/invoices/{inv['id']}", headers=H).json()


def test_payables_group_unpaid_invoices_by_due_date(client, H, tmp_path):
    a = _approved(client, H, tmp_path, 800, due_date="2026-03-01", currency="GBP")
    b = _approved(client, H, tmp_path, 801, due_date="2026-03-12", currency="GBP")
    c = _approved(client, H, tmp_path, 802, due_date="2026-06-30", currency="GBP")
    r = client.get("/api/v1/payables?today=2026-03-08", headers=H).json()
    where = {i["id"]: g for g in ("overdue", "this_week", "later", "no_due_date") for i in r[g]["invoices"]}
    assert where[a["id"]] == "overdue" and where[b["id"]] == "this_week" and where[c["id"]] == "later"
    assert "GBP" in r["overdue"]["totals"]
    days = next(i["days"] for i in r["overdue"]["invoices"] if i["id"] == a["id"])
    assert days == -7


def test_payment_run_makes_one_bank_file_then_waits_for_the_bank(client, H, tmp_path):
    rng = random.Random(81)
    invs = [_approved(client, H, tmp_path, 810 + k, iban=generator.iban(rng), currency="EUR") for k in range(2)]
    ids = [i["id"] for i in invs]
    run = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2099-12-01", "invoice_ids": ids}).json()
    assert run["status"] == "draft" and run["invoice_count"] == 2 and run["name"] == "Payment run 2099-12-01"
    # an invoice can sit in one open run only
    again = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2099-12-02", "invoice_ids": ids[:1]})
    assert again.status_code == 409
    # sending needs the bank file first
    assert client.post(f"/api/v1/payment-runs/{run['id']}/sent", headers=H).status_code == 409
    made = client.post(f"/api/v1/payment-runs/{run['id']}/file", headers=H, json={"format": "pain001"}).json()
    assert made["status"] == "file_made" and made["file"]["filename"].startswith("payments-2099-12-01")
    xml = client.get(f"/api/v1/payments/batches/{made['file']['id']}/file", headers=H).text
    assert xml.count("<CdtTrfTxInf>") == 2 and "<Dt>2099-12-01</Dt>" in xml
    # a run with its file cannot change
    assert client.patch(f"/api/v1/payment-runs/{run['id']}", headers=H, json={"remove": ids[:1]}).status_code == 409
    sent = client.post(f"/api/v1/payment-runs/{run['id']}/sent", headers=H).json()
    assert sent["status"] == "sent"
    # sent is not paid: the invoice waits for the bank and cannot be planned again
    inv = client.get(f"/api/v1/invoices/{ids[0]}", headers=H).json()
    assert inv["paid"] is False
    assert any(c["field"] == "payment" and c["new_value"] == "sent" for c in inv["corrections"])
    due = client.get("/api/v1/payables", headers=H).json()
    assert ids[0] in {i["id"] for i in due["awaiting_bank"]["invoices"]}
    assert ids[0] not in {i["id"] for g in ("overdue", "this_week", "later", "no_due_date") for i in due[g]["invoices"]}


def test_only_approved_invoices_join_a_run_and_drafts_can_be_dropped(client, H, tmp_path):
    p, _ = pdf(tmp_path, 830, printed_total="1.00")
    waiting = invoice(client, H, up(client, H, p)["document_id"])
    assert waiting["status"] == "needs_review"
    r = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2099-12-05", "invoice_ids": [waiting["id"]]})
    assert r.status_code == 409
    ok = _approved(client, H, tmp_path, 831)
    run = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2099-12-05", "invoice_ids": [ok["id"]]}).json()
    assert client.delete(f"/api/v1/payment-runs/{run['id']}", headers=H).status_code == 204
    assert client.get(f"/api/v1/invoices/{ok['id']}", headers=H).json()["payment_run_id"] is None


def test_a_clerk_cannot_make_the_bank_file(client, H, users_and_login, tmp_path):
    clerk, boss = users_and_login
    ok = _approved(client, boss, tmp_path, 840)
    run = client.post("/api/v1/payment-runs", headers=clerk, json={"planned_date": "2099-12-06", "invoice_ids": [ok["id"]]}).json()
    assert run["created_by"] == "Clara Clerk"
    assert client.post(f"/api/v1/payment-runs/{run['id']}/file", headers=clerk, json={"format": "csv"}).status_code == 403


def test_accounting_export_lists_approved_and_paid_invoices(client, H, tmp_path):
    a = _approved(client, H, tmp_path, 850, currency="BDT")
    csv_text = client.get("/api/v1/exports/accounting?format=csv&status=approved", headers=H).text
    assert a["id"] in csv_text
    r = client.get("/api/v1/exports/accounting?format=tally&status=all", headers=H)
    assert r.status_code == 200 and r.headers["content-type"].startswith("application/xml")
    assert int(r.headers["x-vouchers"]) >= 1
    assert client.get("/api/v1/exports/accounting?format=xls", headers=H).status_code == 422


def test_notes_keep_who_wrote_what_and_find_mentions(client, H, users_and_login, tmp_path):
    clerk, boss = users_and_login
    p, _ = pdf(tmp_path, 860)
    inv = invoice(client, boss, up(client, boss, p)["document_id"])
    r = client.post(f"/api/v1/invoices/{inv['id']}/notes", headers=clerk,
                    json={"body": "Supplier says the total is right, @boss1 please confirm. @nobody99"})
    assert r.status_code == 201
    n = r.json()
    assert n["author"] == "Clara Clerk" and n["mentions"] == ["boss1"]
    notes = client.get(f"/api/v1/invoices/{inv['id']}/notes", headers=boss).json()
    assert [x["body"] for x in notes][-1].startswith("Supplier says")
    mine = client.get("/api/v1/notes/mentions", headers=boss).json()
    assert any(m["id"] == n["id"] and m["supplier_name"] == inv["supplier_name"] for m in mine)
    assert not any(m["id"] == n["id"] for m in client.get("/api/v1/notes/mentions", headers=clerk).json())
    # the note is part of the audit log
    hist = client.get(f"/api/v1/invoices/{inv['id']}", headers=boss).json()["corrections"]
    assert any(c["field"] == "note" and c["corrected_by"] == "Clara Clerk" for c in hist)
    assert client.post(f"/api/v1/invoices/{inv['id']}/notes", headers=clerk, json={"body": "   "}).status_code == 422


def test_admin_adds_limits_and_disables_people(client, H, users_and_login):
    clerk, boss = users_and_login
    from sqlalchemy import update

    from app.db.models import User
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        db.execute(update(User).where(User.username == "boss1").values(is_admin=True))
        db.commit()
    assert client.get("/api/v1/users", headers=clerk).status_code == 403
    r = client.post("/api/v1/users", headers=boss, json={"username": "rina", "name": "Rina Das", "role": "clerk",
                                                         "password": "rina-pass-1", "approval_limit": "2500"})
    assert r.status_code == 201 and r.json()["effective_limit"] == 2500.0
    uid = r.json()["id"]
    assert client.post("/api/v1/users", headers=boss, json={"username": "rina", "name": "Again", "password": "xxxxxxxx1"}).status_code == 409
    rina = client.post("/api/v1/auth/login", headers=H, json={"username": "rina", "password": "rina-pass-1"})
    assert rina.status_code == 200 and rina.json()["approval_limit"] == 2500.0
    # disabled: the open session stops working and a new sign-in is refused
    tok = {**H, "Authorization": f"Bearer {rina.json()['token']}"}
    assert client.patch(f"/api/v1/users/{uid}", headers=boss, json={"active": False}).json()["active"] is False
    assert client.get("/api/v1/auth/me", headers=tok).status_code == 401
    assert client.post("/api/v1/auth/login", headers=H, json={"username": "rina", "password": "rina-pass-1"}).status_code == 401
    me = next(u for u in client.get("/api/v1/users", headers=boss).json() if u["username"] == "boss1")
    assert client.patch(f"/api/v1/users/{me['id']}", headers=boss, json={"active": False}).status_code == 409


def test_a_personal_approval_limit_stops_a_larger_invoice(client, H, users_and_login, tmp_path):
    clerk, boss = users_and_login
    from sqlalchemy import update

    from app.db.models import User
    from app.db.session import SessionLocal
    with SessionLocal() as db:
        db.execute(update(User).where(User.username == "boss1").values(approval_limit=1))
        db.commit()
    try:
        p, _ = pdf(tmp_path, 870)
        inv = invoice(client, boss, up(client, boss, p)["document_id"])
        r = client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=boss, json={})
        assert r.status_code == 403 and "approval limit" in r.json()["detail"]
    finally:
        with SessionLocal() as db:
            db.execute(update(User).where(User.username == "boss1").values(approval_limit=None))
            db.commit()


def test_bulk_approval_follows_the_single_approval_rules(client, H, users_and_login, tmp_path):
    clerk, boss = users_and_login
    from app.core.config import get_settings
    made = []
    # fixed supplier names: a random one can come out a letter or two from a supplier
    # an earlier test approved, and that lookalike error would block the small invoice
    names = {880: "Kestrel Paper Ltd", 881: "Orchard Lane Print Ltd", 884: "Tamarind Freight Ltd", 885: "Quayside Office Supply Ltd"}
    for seed, name in names.items():
        p, _ = pdf(tmp_path, seed, supplier_name=name)
        made.append(invoice(client, boss, up(client, boss, p)["document_id"]))
    made.sort(key=lambda i: float(i["total"]))
    small, big = made[0], made[-1]
    p, _ = pdf(tmp_path, 882, supplier_name="Harbour Sign Works Ltd", printed_total="3.00")
    broken = invoice(client, boss, up(client, boss, p)["document_id"])
    assert any(f["severity"] in ("error", "critical") for f in broken["findings_list"])
    s = get_settings()
    old = s.approval_limit
    s.approval_limit = float(big["total"])  # the clerk may approve below the largest one only
    try:
        r = client.post("/api/v1/invoices/approve-bulk", headers=clerk,
                        json={"invoice_ids": [small["id"], big["id"], broken["id"]]}).json()
    finally:
        s.approval_limit = old
    reasons = {x["id"]: x["reason"] for x in r["skipped"]}
    assert r["approved"] == [small["id"]]
    assert "approver" in reasons[big["id"]]
    assert "error" in reasons[broken["id"]]
    assert client.get(f"/api/v1/invoices/{small['id']}", headers=boss).json()["approved_by"] == "Clara Clerk"
    assert client.get(f"/api/v1/invoices/{broken['id']}", headers=boss).json()["status"] != "approved"
