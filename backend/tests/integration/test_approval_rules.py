"""Approval rules an admin sets: two approvers in order, delegation while
someone is away, reminders, and four eyes on top of every rule."""
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import delete, select, update

from app.db.models import ApprovalRule, Delegation, InvoiceNote, User
from app.db.session import SessionLocal
from app.pipeline import approval
from tests.integration.test_payment_truth import _second_approver
from tests.integration.test_product import invoice, pdf, up, users_and_login  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("db_ready")


def _small_invoice(client, H, tmp_path, start, supplier):
    """An invoice under the fixed approval limit, so only the rules decide who approves."""
    seed = next(s for s in range(start, start + 30) if Decimal(pdf(tmp_path, s, supplier_name=supplier, currency="GBP")[1]["total"]) < 9000)
    p, _ = pdf(tmp_path, seed, supplier_name=supplier, currency="GBP")
    return invoice(client, H, up(client, H, p)["document_id"])


def _user_id(username):
    with SessionLocal() as db:
        return db.scalar(select(User.id).where(User.username == username))


def _make_admin(username):
    with SessionLocal() as db:
        db.execute(update(User).where(User.username == username).values(is_admin=True))
        db.commit()


def _off(rule_id):
    """Removes the test's rule and delegations, so later tests approve as before
    and the people they point to can be removed by other tests."""
    with SessionLocal() as db:
        db.execute(delete(ApprovalRule).where(ApprovalRule.id == rule_id))
        db.execute(delete(Delegation))
        db.commit()


def test_two_approvers_in_order_and_never_the_same_person_twice(client, H, users_and_login, tmp_path):  # noqa: F811
    clerk, boss = users_and_login
    other = _second_approver(client, H)
    _make_admin("boss1")
    inv = _small_invoice(client, boss, tmp_path, 1900, "Two Step Supplies Ltd")
    rule = client.post("/api/v1/approval-rules", headers=boss, json={
        "name": "Two Step test", "priority": 1, "supplier_norm": inv["supplier_key"],
        "step1_role": "approver", "step2_role": None, "step2_user_id": _user_id("boss2")}).json()
    try:
        assert client.post("/api/v1/approval-rules", headers=clerk, json={"name": "x"}).status_code == 403
        first = client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=boss, json={}).json()
        assert first["status"] == "waiting" and first["step"] == 1 and first["waiting_for"] == "Babita Second"
        assert client.get(f"/api/v1/invoices/{inv['id']}", headers=boss).json()["status"] != "approved"
        again = client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=boss, json={})
        assert again.status_code == 403 and "Babita Second" in again.json()["detail"]
        assert client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=clerk, json={}).status_code == 403
        done = client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=other, json={}).json()
        assert done["status"] == "approved"
        steps = client.get(f"/api/v1/invoices/{inv['id']}/approvals", headers=boss).json()
        assert steps["rule"] == "Two Step test" and [s["given_by"] for s in steps["steps"]] == ["Bilal Boss", "Babita Second"]
    finally:
        _off(rule["id"])


def test_a_delegate_approves_on_behalf_of_someone_away(client, H, users_and_login, tmp_path):  # noqa: F811
    clerk, boss = users_and_login
    _second_approver(client, H)
    _make_admin("boss1")
    inv = _small_invoice(client, boss, tmp_path, 1950, "Away Approver Ltd")
    rule = client.post("/api/v1/approval-rules", headers=boss, json={
        "name": "Named approver test", "priority": 1, "supplier_norm": inv["supplier_key"],
        "step1_role": None, "step1_user_id": _user_id("boss2")}).json()
    try:
        assert client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=clerk, json={}).status_code == 403
        today = date.today()
        r = client.post("/api/v1/delegations", headers=boss, json={"from_user_id": _user_id("boss2"), "to_user_id": _user_id("clerk1"),
                                                                    "starts_on": str(today), "ends_on": str(today + timedelta(days=3))})
        assert r.status_code == 201
        ok = client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=clerk, json={}).json()
        assert ok["status"] == "approved"
        steps = client.get(f"/api/v1/invoices/{inv['id']}/approvals", headers=boss).json()["steps"]
        assert steps[0]["given_by"] == "Clara Clerk" and steps[0]["on_behalf_of"] == "Babita Second"
    finally:
        _off(rule["id"])


def test_a_waiting_invoice_gets_one_reminder(client, H, tmp_path):
    p, _ = pdf(tmp_path, 1990, supplier_name="Reminder Test Ltd", currency="GBP", printed_total="1.00")
    inv = invoice(client, H, up(client, H, p)["document_id"])
    assert inv["status"] == "needs_review"
    later = datetime.now(timezone.utc) + timedelta(days=5)
    with SessionLocal() as db:
        assert approval.remind(db, 3, now=later) >= 1
        db.commit()
        again = approval.remind(db, 3, now=later)
        db.commit()
        notes = db.scalars(select(InvoiceNote).where(InvoiceNote.invoice_id == inv["id"], InvoiceNote.author == "Reminder")).all()
    assert len(notes) == 1 and "waited more than 3 days" in notes[0].body
    assert again == 0
