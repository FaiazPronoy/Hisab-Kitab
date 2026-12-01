"""Bank statements against real payments, through the API: confirm by
reference, never confirm a wrong amount, find returns, add no line twice."""
import csv
import io
import random
from decimal import Decimal

import pytest

from eval import generator
from tests.integration.test_payment_truth import _second_approver
from tests.integration.test_product import _approved, users_and_login  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("db_ready")


def camt(entries, opening="10000.00", closing=None, account="BD12OURACCOUNT0001", ccy="EUR") -> bytes:
    """A small camt.053.001.08 statement. entries: (amount, CRDT or DBIT, EndToEndId, name, text, date)."""
    moved = sum((Decimal(a) if ind == "CRDT" else -Decimal(a)) for a, ind, *_ in entries)
    closing = closing or f"{Decimal(opening) + moved:.2f}"
    ntry = "".join(f"""<Ntry><Amt Ccy="{ccy}">{a}</Amt><CdtDbtInd>{ind}</CdtDbtInd><Sts><Cd>BOOK</Cd></Sts>
      <BookgDt><Dt>{day}</Dt></BookgDt><AcctSvcrRef>REF{k}</AcctSvcrRef><NtryDtls><TxDtls><Refs><EndToEndId>{ref or 'NOTPROVIDED'}</EndToEndId></Refs>
      <RltdPties><Cdtr><Pty><Nm>{name}</Nm></Pty></Cdtr></RltdPties><RmtInf><Ustrd>{text}</Ustrd></RmtInf></TxDtls></NtryDtls></Ntry>"""
                   for k, (a, ind, ref, name, text, day) in enumerate(entries))
    return f"""<?xml version="1.0" encoding="utf-8"?><Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08">
      <BkToCstmrStmt><GrpHdr><MsgId>T</MsgId></GrpHdr><Stmt><Id>S</Id><Acct><Id><IBAN>{account}</IBAN></Id><Ccy>{ccy}</Ccy></Acct>
      <Bal><Tp><CdOrPrtry><Cd>OPBD</Cd></CdOrPrtry></Tp><Amt Ccy="{ccy}">{opening}</Amt><CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>2026-12-01</Dt></Dt></Bal>
      <Bal><Tp><CdOrPrtry><Cd>CLBD</Cd></CdOrPrtry></Tp><Amt Ccy="{ccy}">{closing}</Amt><CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>2026-12-31</Dt></Dt></Bal>
      {ntry}</Stmt></BkToCstmrStmt></Document>""".encode()


def upload(client, H, name, data, profile=None):
    form = {"profile": profile} if profile else {}
    return client.post("/api/v1/bank-statements", headers=H, files={"file": (name, data)}, data=form)


def sent_run(client, H, tmp_path, seed, n=1):
    rng = random.Random(seed)
    invs = [_approved(client, H, tmp_path, seed + k, iban=generator.iban(rng), currency="EUR") for k in range(n)]
    run = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2099-12-02", "invoice_ids": [i["id"] for i in invs]}).json()
    client.post(f"/api/v1/payment-runs/{run['id']}/file", headers=H, json={"format": "pain001"})
    client.post(f"/api/v1/payment-runs/{run['id']}/sent", headers=H)
    detail = client.get(f"/api/v1/payment-runs/{run['id']}", headers=H).json()
    return detail, invs


def test_a_statement_confirms_by_reference_and_is_never_counted_twice(client, H, tmp_path):
    detail, invs = sent_run(client, H, tmp_path, 1300)
    item = detail["items"][0]
    from datetime import date
    today = date.today().isoformat()
    data = camt([(item["amount"], "DBIT", item["end_to_end_id"], item["creditor_name"], "Invoice", today)])
    r = upload(client, H, "stmt.xml", data)
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["reconciliation"] == {"confirm": 1} and body["balance_ok"] is True and body["lines_added"] == 1
    assert client.get(f"/api/v1/invoices/{invs[0]['id']}", headers=H).json()["paid"] is True
    last = client.get(f"/api/v1/payment-items/{item['id']}/timeline", headers=H).json()[-1]
    assert (last["to_state"], last["source"], last["payload"]["tier"]) == ("confirmed", "bank_statement", "1")

    again = upload(client, H, "stmt-again.xml", data).json()
    assert (again["lines_added"], again["lines_known"], again["reconciliation"]) == (0, 1, {})


def test_a_bank_fee_is_an_exception_that_a_second_approver_settles(client, H, users_and_login, tmp_path):  # noqa: F811
    clerk, boss = users_and_login
    other = _second_approver(client, H)
    detail, invs = sent_run(client, boss, tmp_path, 1310)
    item = detail["items"][0]
    fee = f"{Decimal(item['amount']) + Decimal('15.00'):.2f}"
    from datetime import date
    body = upload(client, boss, "fee.xml", camt([(fee, "DBIT", item["end_to_end_id"], "x", "Invoice", date.today().isoformat())])).json()
    assert body["reconciliation"] == {"exception": 1}
    assert client.get(f"/api/v1/payment-items/{item['id']}", headers=boss).json()["status"] == "exception"
    assert client.get(f"/api/v1/invoices/{invs[0]['id']}", headers=boss).json()["paid"] is False

    view = client.get("/api/v1/reconciliation", headers=boss).json()
    line = next(x for x in view["needs_attention"] if item["id"] in x["payment_item_ids"])
    assert line["problem"] == "amount_mismatch" and line["evidence"]["difference"] == "15.00"
    why = {"action": "accept", "reason": "the 15.00 is our bank's transfer fee, booked separately"}
    assert client.post(f"/api/v1/bank-lines/{line['id']}/decide", headers=boss, json=why).status_code == 403
    assert client.post(f"/api/v1/bank-lines/{line['id']}/decide", headers=clerk, json=why).status_code == 403
    ok = client.post(f"/api/v1/bank-lines/{line['id']}/decide", headers=other, json=why)
    assert ok.status_code == 200 and ok.json()["status"] == "resolved"
    assert client.get(f"/api/v1/payment-items/{item['id']}", headers=boss).json()["status"] == "confirmed"


def test_money_coming_back_returns_the_payment(client, H, tmp_path):
    detail, invs = sent_run(client, H, tmp_path, 1320)
    item = detail["items"][0]
    from datetime import date
    today = date.today().isoformat()
    upload(client, H, "paid.xml", camt([(item["amount"], "DBIT", item["end_to_end_id"], "x", "Invoice", today)], account="BDRET1"))
    back = upload(client, H, "back.xml", camt([(item["amount"], "CRDT", None, "x", f"RETURN {item['end_to_end_id']} account closed", today)],
                                              account="BDRET1")).json()
    assert back["reconciliation"] == {"return": 1}
    assert client.get(f"/api/v1/payment-items/{item['id']}", headers=H).json()["status"] == "returned"
    assert client.get(f"/api/v1/invoices/{invs[0]['id']}", headers=H).json()["paid"] is False


def test_a_bangladeshi_csv_with_a_saved_mapping_confirms_by_invoice_number(client, H, tmp_path):
    detail, invs = sent_run(client, H, tmp_path, 1330)
    item = detail["items"][0]
    prof = {"name": "Test Sonali export", "mapping": {"booking_date": "Txn Date", "description": "Particulars", "debit": "Withdrawal",
                                                      "credit": "Deposit", "counterparty_name": "Beneficiary"}, "currency": "EUR"}
    assert client.post("/api/v1/bank-profiles", headers=H, json=prof).status_code == 201
    from datetime import date
    day = date.today().strftime("%d/%m/%Y")
    # written with the csv module: a supplier name such as "Jones, Lee and Jones" holds a comma
    buf = io.StringIO()
    csv.writer(buf, lineterminator="\n").writerows([
        ["Txn Date", "Particulars", "Beneficiary", "Withdrawal", "Deposit"],
        [day, f"EFT {invs[0]['invoice_number']} supplier payment", item["creditor_name"], item["amount"], ""],
        [day, '=HYPERLINK("http://evil") fee', "Unknown Payee", "12.00", ""]])
    csv_text = buf.getvalue()
    body = upload(client, H, "sonali.csv", csv_text.encode(), profile="Test Sonali export").json()
    assert body["reconciliation"].get("confirm") == 1 and body["reconciliation"].get("unmatched") == 1
    assert client.get(f"/api/v1/payment-items/{item['id']}", headers=H).json()["status"] == "confirmed"
    view = client.get("/api/v1/reconciliation", headers=H).json()
    assert any(x["description"].startswith("=HYPERLINK") for x in view["unmatched"])
    exported = client.get("/api/v1/reconciliation/export.csv", headers=H).text
    assert "'=HYPERLINK" in exported and "\n=HYPERLINK" not in exported


def test_a_payment_sent_long_ago_and_never_seen_is_listed(client, H, tmp_path):
    detail, _ = sent_run(client, H, tmp_path, 1340)
    item = detail["items"][0]
    view = client.get("/api/v1/reconciliation?today=2099-01-01", headers=H).json()
    assert item["id"] in {p["id"] for p in view["stale_payments"]}


def test_statement_xml_with_entities_is_refused(client, H):
    evil = b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]><Document>&x;</Document>'
    r = upload(client, H, "evil.xml", evil)
    assert r.status_code == 422 and "DOCTYPE" in r.json()["detail"]
