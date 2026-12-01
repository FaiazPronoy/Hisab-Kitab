"""Paid means the bank confirmed it. One payment item per invoice in a bank
file, a state machine that refuses illegal moves, an append-only hash-chained
event log, and two requests at once that can never apply the same move twice."""
import random
import threading
from xml.etree import ElementTree as ET

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.db.models import PaymentEvent, PaymentItem
from app.db.session import SessionLocal
from app.pipeline import payment_state
from eval import generator
from tests.integration.test_product import _approved, users_and_login  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("db_ready")
NS = {"p": "urn:iso:std:iso:20022:tech:xsd:pain.001.001.09"}
# EPC SCT customer-to-PSP guidelines 2025, 1.4: Latin characters, no leading, trailing or double slash
LATIN = set("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789/-?:().,'+ ")


def _run_with_file(client, H, tmp_path, seed, n=2, fmt="pain001", ccy="EUR"):
    rng = random.Random(seed)
    invs = [_approved(client, H, tmp_path, seed + k, iban=generator.iban(rng), currency=ccy) for k in range(n)]
    run = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2099-12-10",
                                                               "invoice_ids": [i["id"] for i in invs]}).json()
    made = client.post(f"/api/v1/payment-runs/{run['id']}/file", headers=H, json={"format": fmt})
    assert made.status_code == 200, made.text
    detail = client.get(f"/api/v1/payment-runs/{run['id']}", headers=H).json()
    return run, made.json(), detail, invs


def _item_of(detail, invoice_id):
    return next(i for i in detail["items"] if i["invoice_id"] == invoice_id)


def test_each_invoice_gets_a_unique_bank_reference_in_both_file_formats(client, H, tmp_path):
    run, made, detail, invs = _run_with_file(client, H, tmp_path, 1100)
    refs = [i["end_to_end_id"] for i in detail["items"]]
    assert len(refs) == 2 and len(set(refs)) == 2
    for r in refs:
        assert 1 <= len(r) <= 35 and set(r) <= LATIN and not r.startswith("/") and not r.endswith("/") and "//" not in r
    root = ET.fromstring(client.get(f"/api/v1/payments/batches/{made['file']['id']}/file", headers=H).text)
    in_file = {t.find("p:PmtId/p:EndToEndId", NS).text: t.find("p:RmtInf/p:Ustrd", NS).text for t in root.findall(".//p:CdtTrfTxInf", NS)}
    assert set(in_file) == set(refs)
    # the supplier still reads its own invoice number in the remittance information
    numbers = {i["invoice_number"] for i in invs}
    assert {u.replace("Invoice ", "") for u in in_file.values()} == numbers

    run2, made2, detail2, _ = _run_with_file(client, H, tmp_path, 1110, n=1, fmt="csv")
    csv_text = client.get(f"/api/v1/payments/batches/{made2['file']['id']}/file", headers=H).text
    header, row = csv_text.strip().splitlines()[:2]
    assert header.endswith(",end_to_end_id") and row.endswith(detail2["items"][0]["end_to_end_id"])


def test_illegal_moves_are_refused_with_409(client, H, users_and_login, tmp_path):  # noqa: F811
    clerk, boss = users_and_login
    run, _, detail, invs = _run_with_file(client, boss, tmp_path, 1120, n=1)
    item = detail["items"][0]
    reason = {"reason": "bank statement line 12 shows the debit"}
    # a file that was never sent cannot be confirmed, failed or returned
    other = _second_approver(client, H)
    assert client.post(f"/api/v1/payment-items/{item['id']}/confirm", headers=other, json=reason).status_code == 409
    assert client.post(f"/api/v1/payment-items/{item['id']}/return", headers=boss, json=reason).status_code == 409
    assert client.post(f"/api/v1/payment-runs/{run['id']}/sent", headers=boss).status_code == 200
    assert client.post(f"/api/v1/payment-runs/{run['id']}/sent", headers=boss).status_code == 409
    assert client.post(f"/api/v1/payment-items/{item['id']}/cancel", headers=boss, json=reason).status_code == 409


def _second_approver(client, H):
    from scripts.create_user import ensure_user
    ensure_user("boss2", "Babita Second", "approver", "pw-boss2")
    r = client.post("/api/v1/auth/login", headers=H, json={"username": "boss2", "password": "pw-boss2"})
    return {**H, "Authorization": f"Bearer {r.json()['token']}"}


def test_paid_only_when_confirmed_and_unpaid_again_when_returned(client, H, users_and_login, tmp_path):  # noqa: F811
    clerk, boss = users_and_login
    other = _second_approver(client, H)
    run, _, detail, invs = _run_with_file(client, boss, tmp_path, 1130, n=1, ccy="BDT")
    item, inv_id = detail["items"][0], invs[0]["id"]
    why = {"reason": "Sonali Bank advice 4471 shows the debit"}
    client.post(f"/api/v1/payment-runs/{run['id']}/sent", headers=boss)

    # four eyes: the one who made the file cannot confirm; a clerk cannot either; a reason is needed
    assert client.post(f"/api/v1/payment-items/{item['id']}/confirm", headers=boss, json=why).status_code == 403
    assert client.post(f"/api/v1/payment-items/{item['id']}/confirm", headers=clerk, json=why).status_code == 403
    assert client.post(f"/api/v1/payment-items/{item['id']}/confirm", headers=other, json={"reason": "ok"}).status_code == 422
    tally = client.get("/api/v1/exports/accounting?format=tally&status=all", headers=boss).text
    assert f"PAY-{invs[0]['invoice_number']}" not in tally

    ok = client.post(f"/api/v1/payment-items/{item['id']}/confirm", headers=other, json=why)
    assert ok.status_code == 200 and ok.json()["status"] == "confirmed"
    assert client.get(f"/api/v1/invoices/{inv_id}", headers=boss).json()["paid"] is True
    assert client.get(f"/api/v1/payment-runs/{run['id']}", headers=boss).json()["status"] == "confirmed"
    # only a confirmed payment becomes a Tally payment voucher
    tally = client.get("/api/v1/exports/accounting?format=tally&status=all", headers=boss).text
    assert f"PAY-{invs[0]['invoice_number']}" in tally

    back = client.post(f"/api/v1/payment-items/{item['id']}/return", headers=boss, json={"reason": "beneficiary account closed, money back"})
    assert back.status_code == 200
    inv = client.get(f"/api/v1/invoices/{inv_id}", headers=boss).json()
    assert inv["paid"] is False and inv["payment_run_id"] is None
    due = client.get("/api/v1/payables", headers=boss).json()
    assert inv_id in {i["id"] for g in ("overdue", "this_week", "later", "no_due_date") for i in due[g]["invoices"]}
    # the history stays, and the invoice can be planned again
    steps = [e["to_state"] for e in client.get(f"/api/v1/payment-items/{item['id']}/timeline", headers=boss).json()]
    assert steps == ["file_created", "sent", "confirmed", "returned"]
    again = client.post("/api/v1/payment-runs", headers=boss, json={"planned_date": "2099-12-20", "invoice_ids": [inv_id]})
    assert again.status_code == 201


def test_an_invoice_can_have_only_one_active_payment(client, H, tmp_path):
    _, _, detail, _ = _run_with_file(client, H, tmp_path, 1140, n=1)
    item = detail["items"][0]
    with SessionLocal() as db:
        first = db.get(PaymentItem, item["id"])
        db.add(PaymentItem(batch_id=first.batch_id, invoice_id=first.invoice_id, end_to_end_id="HKDUPLICATETEST0001",
                           amount=first.amount, currency=first.currency, status="sent"))
        with pytest.raises(IntegrityError):
            db.commit()


def test_payment_events_cannot_be_changed_or_deleted(client, H, tmp_path):
    _run_with_file(client, H, tmp_path, 1150, n=1)
    with SessionLocal() as db:
        eid = db.scalar(select(PaymentEvent.id).order_by(PaymentEvent.id.desc()).limit(1))
        for sql in ("UPDATE payment_events SET reason = 'edited' WHERE id = :i", "DELETE FROM payment_events WHERE id = :i"):
            with pytest.raises(DBAPIError, match="append-only"):
                db.execute(text(sql), {"i": eid})
            db.rollback()


def test_the_hash_chain_finds_a_changed_event(client, H, tmp_path):
    _run_with_file(client, H, tmp_path, 1160, n=2)
    assert client.get("/api/v1/payment-events/verify", headers=H).json()["ok"] is True
    with SessionLocal() as db:
        victim = db.scalar(select(PaymentEvent.id).order_by(PaymentEvent.id.desc()).offset(1).limit(1))
        # only someone who can switch the trigger off can do this; the chain still shows it
        db.execute(text("ALTER TABLE payment_events DISABLE TRIGGER payment_events_no_change"))
        db.execute(text("UPDATE payment_events SET actor_name = 'someone else' WHERE id = :i"), {"i": victim})
        db.execute(text("ALTER TABLE payment_events ENABLE TRIGGER payment_events_no_change"))
        db.commit()
    try:
        r = client.get("/api/v1/payment-events/verify", headers=H).json()
        assert r["ok"] is False and r["broken_at"] == victim
    finally:
        with SessionLocal() as db:
            db.execute(text("ALTER TABLE payment_events DISABLE TRIGGER payment_events_no_change"))
            db.execute(text("UPDATE payment_events SET actor_name = 'api' WHERE id = :i"), {"i": victim})
            db.execute(text("ALTER TABLE payment_events ENABLE TRIGGER payment_events_no_change"))
            db.commit()
    assert client.get("/api/v1/payment-events/verify", headers=H).json()["ok"] is True


def test_the_same_move_sent_twice_at_once_happens_once(client, H, tmp_path):
    run, _, detail, _ = _run_with_file(client, H, tmp_path, 1170, n=1)
    item_id = detail["items"][0]["id"]
    client.post(f"/api/v1/payment-runs/{run['id']}/sent", headers=H)
    gate = threading.Barrier(2)
    results = []

    def fail_it():
        with SessionLocal() as db:
            gate.wait()
            try:
                payment_state.move(db, item_id, "failed", "api", None, "manual", "two clicks at once")
                db.commit()
                results.append("moved")
            except payment_state.PaymentStateError:
                db.rollback()
                results.append("refused")

    threads = [threading.Thread(target=fail_it) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(results) == ["moved", "refused"]
    with SessionLocal() as db:
        n = db.scalar(select(text("count(*)")).select_from(PaymentEvent).where(
            PaymentEvent.payment_item_id == item_id, PaymentEvent.to_state == "failed"))
        assert n == 1
        assert payment_state.verify_chain(db)["ok"] is True


def test_the_same_bank_file_requested_twice_at_once_is_made_once(client, H, tmp_path):
    rng = random.Random(1180)
    invs = [_approved(client, H, tmp_path, 1180 + k, iban=generator.iban(rng), currency="EUR") for k in range(2)]
    run = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2099-12-11",
                                                               "invoice_ids": [i["id"] for i in invs]}).json()
    gate = threading.Barrier(2)
    codes = []

    def make():
        gate.wait()
        codes.append(client.post(f"/api/v1/payment-runs/{run['id']}/file", headers=H, json={"format": "pain001"}).status_code)

    threads = [threading.Thread(target=make) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(codes) == [200, 409]
    with SessionLocal() as db:
        items = db.scalars(select(PaymentItem).where(PaymentItem.run_id == run["id"])).all()
        assert len(items) == 2 and len({i.batch_id for i in items}) == 1


@pytest.mark.parametrize("statuses, expected", [
    ([], "draft"), (["file_created", "file_created"], "file_made"), (["sent", "file_created"], "sent"),
    (["confirmed", "sent"], "partly_confirmed"), (["confirmed", "confirmed"], "confirmed"),
    (["confirmed", "exception"], "needs_attention"), (["returned"], "needs_attention"),
    (["cancelled", "cancelled"], "cancelled"), (["cancelled", "confirmed"], "confirmed"),
])
def test_run_status_comes_from_its_items(statuses, expected):
    assert payment_state.run_status(statuses) == expected
