"""Holes closed after the product was complete: reading needs a session, an
approval does not outlive the values it was given for, nobody confirms their
own payments with their own statement, and nothing approved is read away."""
import io
import random
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select, text

from app.core.config import get_settings
from app.db.models import Correction, InvoiceApproval, PaymentEvent, PurchaseOrderLine
from app.db.session import SessionLocal
from app.main import app
from app.pipeline import payment_state
from eval import generator
from tests.integration.test_approval_rules import _make_admin, _off, _small_invoice, _user_id
from tests.integration.test_bank_reconciliation import camt, sent_run, upload
from tests.integration.test_payment_truth import _second_approver
from tests.integration.test_product import _approved, invoice, pdf, up, users_and_login  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("db_ready")
TODAY = date.today().isoformat()
OPEN = {"/api/v1/auth/login", "/api/v1/auth/demo", "/api/v1/system", "/api/v1/health"}


def test_every_route_needs_a_session_except_signing_in(client, H, users_and_login):  # noqa: F811
    some = "00000000-0000-0000-0000-000000000000"
    checked = 0
    for path, methods in app.openapi()["paths"].items():
        if not path.startswith("/api/v1") or path in OPEN:
            continue
        url = path.replace("{n}", "1").replace("{key}", "x")
        for part in ("line_id", "user_id", "rule_id", "rate_id", "delegation_id"):
            url = url.replace("{" + part + "}", "1")
        while "{" in url:
            url = url[:url.index("{")] + some + url[url.index("}") + 1:]
        for m in methods:
            r = client.request(m.upper(), url, headers=H)
            assert r.status_code == 401, f"{m} {path} answered {r.status_code} without a session"
            checked += 1
    assert checked > 70


def test_a_new_password_ends_the_old_sessions(client, H, users_and_login):  # noqa: F811
    from scripts.create_user import ensure_user
    ensure_user("pwuser", "Pia Password", "clerk", "old-password")
    r = client.post("/api/v1/auth/login", headers=H, json={"username": "pwuser", "password": "old-password"}).json()
    old = {**H, "Authorization": f"Bearer {r['token']}"}
    assert client.post("/api/v1/auth/password", headers=old, json={"current": "wrong", "new": "new-password"}).status_code == 403
    fresh = client.post("/api/v1/auth/password", headers=old, json={"current": "old-password", "new": "new-password"})
    assert fresh.status_code == 200
    assert client.get("/api/v1/auth/me", headers=old).status_code == 401
    assert client.get("/api/v1/auth/me", headers={**H, "Authorization": f"Bearer {fresh.json()['token']}"}).status_code == 200


def test_a_change_withdraws_the_approvals_given_before_it(client, H, users_and_login, tmp_path):  # noqa: F811
    clerk, boss = users_and_login
    other = _second_approver(client, H)
    _make_admin("boss1")
    inv = _small_invoice(client, boss, tmp_path, 4100, "Withdrawn Approval Ltd")
    rule = client.post("/api/v1/approval-rules", headers=boss, json={
        "name": "Two people", "priority": 1, "supplier_norm": inv["supplier_key"], "step1_role": "approver", "step2_role": "approver"}).json()
    try:
        assert client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=boss, json={}).json()["status"] == "waiting"
        assert client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=other, json={}).json()["status"] == "approved"
        now = client.get(f"/api/v1/invoices/{inv['id']}", headers=boss).json()
        r = client.patch(f"/api/v1/invoices/{inv['id']}", headers=clerk, json={
            "version": now["version"], "corrections": [{"field": "po_number", "value": "CHANGED-1"}]})
        assert r.status_code == 200 and r.json()["status"] != "approved"
        with SessionLocal() as db:
            assert db.scalars(select(InvoiceApproval).where(InvoiceApproval.invoice_id == inv["id"])).all() == []
            gone = db.scalars(select(Correction).where(Correction.invoice_id == inv["id"], Correction.new_value == "withdrawn")).all()
            assert len(gone) == 2 and {c.corrected_by for c in gone} == {"Clara Clerk"}
        # both people have to approve the changed invoice again
        assert client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=other, json={}).json()["status"] == "waiting"
        assert client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=other, json={}).status_code == 403
        assert client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=boss, json={}).json()["status"] == "approved"
    finally:
        _off(rule["id"])


def test_a_disabled_person_hands_nothing_over(client, H, users_and_login):  # noqa: F811
    clerk, boss = users_and_login
    _make_admin("boss1")
    from scripts.create_user import ensure_user
    ensure_user("leaver", "Lena Leaver", "approver", "pw-leaver1")
    client.patch(f"/api/v1/users/{_user_id('leaver')}", headers=boss, json={"active": False})
    body = {"from_user_id": _user_id("leaver"), "to_user_id": _user_id("clerk1"), "starts_on": TODAY, "ends_on": TODAY}
    assert client.post("/api/v1/delegations", headers=boss, json=body).status_code == 422


def test_a_delegation_can_be_taken_back(client, H, users_and_login):  # noqa: F811
    clerk, boss = users_and_login
    d = client.post("/api/v1/delegations", headers=boss, json={"from_user_id": _user_id("boss1"), "to_user_id": _user_id("clerk1"),
                                                               "starts_on": TODAY, "ends_on": TODAY}).json()
    assert client.delete(f"/api/v1/delegations/{d['id']}", headers=clerk).status_code == 403
    assert client.delete(f"/api/v1/delegations/{d['id']}", headers=boss).status_code == 204
    assert d["id"] not in {x["id"] for x in client.get("/api/v1/delegations", headers=boss).json()}


def test_whoever_made_the_bank_file_cannot_confirm_it_with_their_own_statement(client, H, users_and_login, tmp_path):  # noqa: F811
    clerk, boss = users_and_login
    other = _second_approver(client, H)
    detail, invs = sent_run(client, boss, tmp_path, 4200, n=1)
    item = detail["items"][0]
    data = camt([(item["amount"], "DBIT", item["end_to_end_id"], item["creditor_name"], "Invoice", TODAY)], account="BDMAKER1")
    body = upload(client, boss, "mine.xml", data).json()
    assert body["reconciliation"].get("suggest") == 1 and "confirm" not in body["reconciliation"]
    assert client.get(f"/api/v1/invoices/{invs[0]['id']}", headers=boss).json()["paid"] is False
    line = next(x for x in client.get("/api/v1/reconciliation", headers=boss).json()["needs_attention"] if item["id"] in x["payment_item_ids"])
    why = {"action": "accept", "reason": "seen on the bank's own statement"}
    assert client.post(f"/api/v1/bank-lines/{line['id']}/decide", headers=boss, json=why).status_code == 403
    assert client.post(f"/api/v1/bank-lines/{line['id']}/decide", headers=other, json=why).status_code == 200
    assert client.get(f"/api/v1/invoices/{invs[0]['id']}", headers=boss).json()["paid"] is True


def test_the_clerks_upload_of_the_same_kind_of_statement_confirms(client, H, users_and_login, tmp_path):  # noqa: F811
    clerk, boss = users_and_login
    detail, invs = sent_run(client, boss, tmp_path, 4210, n=1)
    item = detail["items"][0]
    data = camt([(item["amount"], "DBIT", item["end_to_end_id"], item["creditor_name"], "Invoice", TODAY)], account="BDCLERK1")
    assert upload(client, clerk, "theirs.xml", data).json()["reconciliation"].get("confirm") == 1


def test_a_statement_whose_balances_do_not_add_up_confirms_nothing(client, H, users_and_login, tmp_path):  # noqa: F811
    clerk, boss = users_and_login
    detail, _ = sent_run(client, boss, tmp_path, 4220, n=1)
    item = detail["items"][0]
    data = camt([(item["amount"], "DBIT", item["end_to_end_id"], "x", "Invoice", TODAY)], closing="1.00", account="BDWRONG1")
    body = upload(client, clerk, "wrong.xml", data).json()
    assert body["balance_ok"] is False and body["reconciliation"].get("suggest") == 1 and "confirm" not in body["reconciliation"]


def test_a_payment_and_its_return_in_one_statement(client, H, tmp_path):
    detail, invs = sent_run(client, H, tmp_path, 4230, n=1)
    item = detail["items"][0]
    data = camt([(item["amount"], "DBIT", item["end_to_end_id"], "x", "Invoice", TODAY),
                 (item["amount"], "CRDT", None, "x", f"RETURN {item['end_to_end_id']}", TODAY),
                 (item["amount"], "CRDT", None, "x", f"RETURN AGAIN {item['end_to_end_id']}", TODAY)], account="BDBOTH1")
    r = upload(client, H, "both.xml", data)
    assert r.status_code == 201, r.text
    got = r.json()["reconciliation"]  # lines other tests left open are tried again too
    assert (got.get("confirm"), got.get("return"), got.get("exception")) == (1, 1, 1)
    assert client.get(f"/api/v1/payment-items/{item['id']}", headers=H).json()["status"] == "returned"
    assert client.get(f"/api/v1/invoices/{invs[0]['id']}", headers=H).json()["paid"] is False


def test_an_approved_invoice_is_never_read_away(client, H, tmp_path):
    inv = _approved(client, H, tmp_path, 4300, supplier_name="Keep Me Ltd")
    doc = client.get(f"/api/v1/invoices/{inv['id']}", headers=H).json()["document_id"]
    r = client.post(f"/api/v1/documents/{doc}/reprocess", headers=H, json={"scope": "all"})
    assert r.status_code == 409 and "approved" in r.json()["detail"]
    assert client.get(f"/api/v1/invoices/{inv['id']}", headers=H).json()["status"] == "approved"


def test_a_copy_of_a_credit_note_is_taken_off_once(client, H, tmp_path):
    bill = _approved(client, H, tmp_path, 4400, supplier_name="Copy Credit Ltd", currency="EUR", iban=generator.iban(random.Random(4400)))
    p, _ = pdf(tmp_path, 4401, layout="credit_note", supplier_name="Copy Credit Ltd", currency="EUR", original_invoice=bill["invoice_number"])
    again = tmp_path / "copy.pdf"  # the same note in a file with other bytes
    again.write_bytes(p.read_bytes() + b"\n% sent again")
    notes = [invoice(client, H, up(client, H, f)["document_id"]) for f in (p, again)]
    assert notes[0]["id"] != notes[1]["id"]
    for n in notes:
        client.post(f"/api/v1/invoices/{n['id']}/credit-target", headers=H, json={"invoice_id": bill["id"]})
        client.post(f"/api/v1/invoices/{n['id']}/approve", headers=H, json={})
    due = client.get("/api/v1/payables", headers=H).json()
    row = next(i for g in ("overdue", "this_week", "later", "no_due_date") for i in due[g]["invoices"] if i["id"] == bill["id"])
    assert len(row["credits_applied"]) == 1
    assert Decimal(row["amount_due"]) == Decimal(bill["total"]) - abs(Decimal(notes[0]["total"]))


def test_a_payment_date_in_the_past_is_refused(client, H, tmp_path):
    inv = _approved(client, H, tmp_path, 4500, iban=generator.iban(random.Random(4500)), currency="EUR")
    r = client.post("/api/v1/payments/batches", headers=H, json={"invoice_ids": [inv["id"]], "execution_date": "2020-01-01"})
    assert r.status_code == 422 and "passed" in r.json()["detail"]


def test_a_planned_invoice_cannot_go_into_another_file(client, H, tmp_path):
    inv = _approved(client, H, tmp_path, 4510, iban=generator.iban(random.Random(4510)), currency="EUR")
    client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2099-12-01", "invoice_ids": [inv["id"]]})
    assert client.post("/api/v1/payments/batches", headers=H, json={"invoice_ids": [inv["id"]]}).status_code == 409


def test_events_cut_off_the_end_of_the_history_are_found(client, H, tmp_path):
    sent_run(client, H, tmp_path, 4600, n=1)
    with SessionLocal() as db:
        assert payment_state.verify_chain(db)["ok"] is True
        db.execute(text("ALTER TABLE payment_events DISABLE TRIGGER payment_events_no_change"))
        last = db.scalar(select(PaymentEvent.id).order_by(PaymentEvent.id.desc()).limit(1))
        db.execute(text("DELETE FROM payment_events WHERE id = :i"), {"i": last})
        r = payment_state.verify_chain(db)
        db.rollback()
        assert r["ok"] is False and "history ends" in r["why"]


def test_purchase_order_lines_uploaded_twice_are_not_doubled(client, H):
    data = b"PO Number,Item,Qty,Unit Price,Currency\nPO-TWICE-1,Blue widget,10,5.00,BDT\n"
    for _ in range(2):
        r = client.post("/api/v1/procurement/upload", headers=H, data={"kind": "po_lines"}, files={"file": ("po.csv", data)})
        assert r.status_code == 201, r.text
    with SessionLocal() as db:
        rows = db.scalars(select(PurchaseOrderLine).where(PurchaseOrderLine.po_number == "PO-TWICE-1")).all()
        assert [x.quantity for x in rows] == [Decimal("10")]


@pytest.mark.parametrize("path,form", [("/api/v1/procurement/upload", {"kind": "grns"}), ("/api/v1/bank-statements", {}),
                                       ("/api/v1/suppliers/x/statement", {})])
def test_a_damaged_workbook_is_refused_politely(client, H, path, form):
    r = client.post(path, headers=H, data=form, files={"file": ("broken.xlsx", io.BytesIO(b"PK not really a workbook"))})
    assert r.status_code == 422 and r.json()["detail"]


def test_the_demo_batch_stays_out_of_real_books(client, H, monkeypatch):
    for key, value in (("demo_users", False), ("app_env", "production"), ("demo_mode", True)):
        with monkeypatch.context() as m:
            m.setattr(get_settings(), key, value)
            assert client.post("/api/v1/demo/load", headers=H).status_code == 403, key


def test_the_public_demo_takes_no_files_of_any_kind(client, H, monkeypatch):
    monkeypatch.setattr(get_settings(), "demo_mode", True)
    for path, form in (("/api/v1/procurement/upload", {"kind": "grns"}), ("/api/v1/bank-statements", {}), ("/api/v1/suppliers/x/statement", {})):
        r = client.post(path, headers=H, data=form, files={"file": ("a.csv", b"a,b\n1,2\n")})
        assert r.status_code == 403, path


def test_only_an_approver_sets_withholding_and_it_is_logged(client, H, users_and_login, tmp_path):  # noqa: F811
    clerk, boss = users_and_login
    inv = _small_invoice(client, boss, tmp_path, 4700, "Withheld Logged Ltd")
    url = f"/api/v1/suppliers/{inv['supplier_key']}/withholding"
    assert client.put(url, headers=clerk, json={"vds_code": "S032_consultancy"}).status_code == 403
    assert client.put(url, headers=boss, json={"vds_code": "S032_consultancy"}).status_code == 200
    log = client.get(f"/api/v1/invoices/{inv['id']}", headers=boss).json()["corrections"]
    assert any(c["field"] == "withholding" and "S032" in c["new_value"] for c in log)


def test_a_bad_page_size_is_a_clear_error(client, H):
    for url in ("/api/v1/invoices?limit=-1", "/api/v1/invoices?offset=-1", "/api/v1/review-queue?limit=0"):
        assert client.get(url, headers=H).status_code == 422, url


def test_the_numbers_page_gets_its_series(client, H, tmp_path):
    _approved(client, H, tmp_path, 4800)
    m = client.get("/api/v1/metrics/summary", headers=H).json()
    assert len(m["weekly"]) == 12 and m["weekly"][-1]["approved"] >= 1
    assert {x["key"]: x["n"] for x in m["approval_times"]}["hour"] >= 1
    counts = [c["n"] for c in m["top_checks"]]
    assert counts == sorted(counts, reverse=True) and len(counts) <= 8
