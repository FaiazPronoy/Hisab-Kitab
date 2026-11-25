"""The audit trail as a CSV: changes, notes, approvals and payment events, filtered and safe to open."""
import csv
import io
import random
from datetime import date, timedelta

import pytest

from eval import generator
from tests.integration.test_product import invoice, pdf, up

pytestmark = pytest.mark.usefixtures("db_ready")


def rows(client, H, **params):
    q = "&".join(f"{k}={v}" for k, v in params.items())
    return list(csv.DictReader(io.StringIO(client.get(f"/api/v1/exports/audit.csv?{q}", headers=H).text)))


def test_every_kind_of_event_is_in_the_audit_export(client, H, tmp_path):
    rng = random.Random(2100)
    p, _ = pdf(tmp_path, 2100, supplier_name="Audit Trail Ltd", currency="EUR", iban=generator.iban(rng))
    inv = invoice(client, H, up(client, H, p)["document_id"])
    client.patch(f"/api/v1/invoices/{inv['id']}", headers=H, json={"version": inv["version"],
                 "corrections": [{"field": "customer_name", "value": "Audit Customer Ltd", "reason": "typo"}]})
    client.post(f"/api/v1/invoices/{inv['id']}/notes", headers=H, json={"body": "=HYPERLINK(\"x\") checked with the supplier"})
    assert client.post(f"/api/v1/invoices/{inv['id']}/approve", headers=H, json={}).status_code == 200
    run = client.post("/api/v1/payment-runs", headers=H, json={"planned_date": "2026-12-20", "invoice_ids": [inv["id"]]}).json()
    client.post(f"/api/v1/payment-runs/{run['id']}/file", headers=H, json={"format": "pain001"})

    got = rows(client, H, invoice_id=inv["id"])
    kinds = {r["kind"] for r in got}
    assert {"change", "note", "approval", "payment event"} <= kinds
    assert all(r["invoice_id"] == inv["id"] for r in got)
    note = next(r for r in got if r["kind"] == "note")
    assert note["to"].startswith("'=HYPERLINK")  # cannot run as a formula
    assert [r["when"] for r in got] == sorted(r["when"] for r in got)

    assert rows(client, H, invoice_id=inv["id"], person="nobody at all") == []
    assert all("audit trail" in r["supplier"].lower() for r in rows(client, H, supplier="Audit Trail"))
    tomorrow = date.today() + timedelta(days=1)
    assert rows(client, H, invoice_id=inv["id"], date_from=tomorrow.isoformat()) == []
