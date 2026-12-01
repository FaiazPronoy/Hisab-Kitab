"""Loads a small demo batch: a clean PDF, a
rotated scan, a corrupted PDF, a multi-invoice PDF, a wrong total, a
ledger workbook, purchase orders, a CSV register and two Bangladeshi VAT
invoices. Then it signs in as the demo approver,
approves two clean invoices, sends one more invoice from a known supplier with
new bank details, and takes the approved ones through a payment run and a bank
statement with one confirmed payment, one exception and one unknown debit."""
import csv
import io
import os
import random
import secrets
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

import openpyxl
from faker import Faker
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.api.routers import system
from app.core.auth import hash_password, make_token
from app.core.config import get_settings
from app.db.models import User
from app.db.session import SessionLocal
from app.main import app
from app.pipeline import inbox
from app.pipeline.reconcile import apply
from eval import degrade, generator

OUT = Path(os.environ.get("DEMO_DIR") or Path(get_settings().storage_dir) / "demo")


def demo_ledger(invs):
    # small payments sheet with a bit of everything: two clean rows, one
    # number shared by the pdf and its scan, two wrong amounts and a ghost
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Payments"
    ws.append(["Invoice No", "Invoice Date", "Supplier", "Total", "Currency"])
    for k, inv in enumerate(invs):
        total = float(inv["total"])
        if k == 3:
            total += 37.5
        ws.append([inv["invoice_number"], inv["invoice_date"], inv["supplier_name"], total, inv["currency"]])
    ws.append(["GHOST-9000", "2026-05-01", "Phantom Supplies Ltd", 199.0, "USD"])
    p = OUT / "ledger.xlsx"
    wb.save(p)
    return p


def demo_purchase_orders(invs):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Purchase orders"
    ws.append(["PO Number", "Supplier", "Amount", "Currency"])
    ws.append(["PO-4471", invs[1]["supplier_name"], float(invs[1]["total"]), invs[1]["currency"]])
    ws.append(["PO-4472", invs[2]["supplier_name"], round(float(invs[2]["total"]) * 0.8, 2), invs[2]["currency"]])
    ws.append(["PO-4473", invs[0]["supplier_name"], 5000.0, invs[0]["currency"]])
    p = OUT / "purchase_orders.xlsx"
    wb.save(p)
    return p


def demo_bangladesh():
    """Two taka invoices: a Mushak 6.3 VAT invoice, and one printed in Bangla
    digits (only when a font with Bengali glyphs is installed)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    from eval import bangladesh
    rng = random.Random(21)
    font = bangladesh.bengali_font()
    out = []
    for i, kind in enumerate(["mushak"] + (["bangla"] if font else [])):
        inv = bangladesh.make(rng, 900 + i, kind)
        p = OUT / f"{'mushak_6_3' if kind == 'mushak' else 'bangla_digits'}.pdf"
        c = canvas.Canvas(str(p), pagesize=A4)
        bangladesh.draw(c, inv, font)
        c.save()
        out.append(p)
    return out


def main():
    """Calls the app in this process, for `make seed` and for the app's own "Load the demo" button."""
    # no context manager: startup work belongs to the server, and it may be the one calling this
    _load(TestClient(app, base_url="http://demo/api/v1"))


def _load(client):
    h = {"X-API-Key": get_settings().api_key}
    boss, payer = ({**h, "Authorization": f"Bearer {token}"} for token in demo_tokens())
    # rendered PDFs carry a timestamp, so a second upload would not be caught as a duplicate
    loaded = {d["filename"] for d in client.get("/documents?limit=200", headers=boss).json()["items"]}
    if "three_invoices.pdf" in loaded:
        print("The demo data is already loaded; nothing to upload.")
        return

    OUT.mkdir(parents=True, exist_ok=True)
    rng = random.Random(3)
    fake = Faker("en_GB")
    Faker.seed(3)  # the same demo every time, so running it twice adds nothing new
    invs = [generator.make(fake, rng, i, lay) for i, lay in enumerate(
        ["classic", "eu_vat", "wholesale", "receipt", "classic", "multipage", "credit_note", "classic"])]
    for inv in invs[:5]:
        inv["iban"] = generator.iban(rng)
    # purchase orders: inv0001 fits its PO, inv0002 bills more than its PO allows, inv0003 cites an unknown PO
    for k, po in ((1, "PO-4471"), (2, "PO-4472"), (3, "PO-4999")):
        invs[k]["po_number"] = po
    files = []
    for inv in invs[:4]:
        p = OUT / f"{inv['id']}.pdf"
        generator.render(inv, p)
        files.append(p)
    invs[4]["printed_total"] = str(generator.money(generator.Decimal(invs[4]["total"]) + 100))
    p = OUT / "wrong_total.pdf"
    generator.render(invs[4], p)
    files.append(p)
    files.append(degrade.write(files[0], OUT, "medium", "tiff", rng))
    m = OUT / "three_invoices.pdf"
    generator.render_many(invs[5:8], m)
    files.append(m)
    bad = OUT / "corrupted.pdf"
    bad.write_bytes(files[1].read_bytes()[:900])
    files.append(bad)
    files.append(demo_ledger(invs[:5]))
    files.append(demo_purchase_orders(invs))
    register = OUT / "register.csv"
    register.write_text("Invoice No;Date;Supplier;Total;Currency\n" + "\n".join(
        f"{i['invoice_number']};{i['invoice_date']};{i['supplier_name']};{i['total'].replace('.', ',')};{i['currency']}" for i in invs[5:8]),
        encoding="cp1252")
    files.append(register)
    files += demo_bangladesh()

    ids = send(files)
    wait(client, boss, ids)

    approved = []
    for name in ("inv0001.pdf", "inv0002.pdf", "mushak_6_3.pdf"):
        doc = next(d for d in client.get("/documents?limit=50", headers=boss).json()["items"] if d["filename"] == name)
        inv = client.get(f"/documents/{doc['id']}", headers=boss).json()["invoices"][0]
        if inv["status"] != "needs_review":
            client.post(f"/invoices/{inv['id']}/approve", headers=boss, json={})
            approved.append(inv)

    # same supplier as inv0001, a new invoice number and a different IBAN
    again = {**invs[1], "invoice_number": invs[1]["invoice_number"] + "-B", "iban": generator.iban(rng)}
    p = OUT / "new_bank_details.pdf"
    generator.render(again, p)
    wait(client, boss, send([p]))
    demo_payments(client, payer, [i for i in approved if i["total"]])


def demo_tokens() -> list[str]:
    """Sessions for the demo approver and for the colleague who made the demo's
    bank file, made here with no password. The colleague signs in nowhere: with
    someone else as the maker, the demo approver may settle the bank lines."""
    if not (get_settings().demo_users or get_settings().demo_mode):
        raise RuntimeError("The demo batch needs DEMO_USERS=true.")
    system.ensure_demo_users()
    with SessionLocal() as db:
        boss = db.scalar(select(User).where(User.username == "farhan", User.active.is_(True)))
        if boss is None:
            raise RuntimeError("The demo reviewer farhan is not set up on this installation.")
        payer = db.scalar(select(User).where(User.username == "rafiq"))
        if payer is None:
            payer = User(username="rafiq", name="Rafiq Ahmed", role="approver", password_hash=hash_password(secrets.token_urlsafe(32)))
            db.add(payer)
            db.commit()
        return [make_token(u.id, u.password_hash) for u in (boss, payer)]


def demo_payments(client, payer, invoices):
    """One payment run at the bank, and a bank statement that is off by a fee on
    the last payment, confirms the others, and shows a debit nobody planned."""
    if not invoices:
        return
    today = date.today()
    run = client.post("/payment-runs", headers=payer, json={"planned_date": today.isoformat(), "name": "Demo run",
                                                           "invoice_ids": [i["id"] for i in invoices]})
    if run.status_code != 201:
        print("no demo run:", run.text[:200])
        return
    rid = run.json()["id"]
    for step, body in (("file", {"format": "csv"}), ("sent", None)):
        r = client.post(f"/payment-runs/{rid}/{step}", headers=payer, json=body)
        if r.status_code != 200:
            print("no demo payment:", r.text[:200])
            return
    items = client.get(f"/payment-runs/{rid}", headers=payer).json()["items"]
    items.sort(key=lambda i: i["currency"] != "BDT")  # the taka payment is confirmed, the foreign one carries the fee
    buf = io.StringIO()
    rows = csv.writer(buf, lineterminator="\n")
    rows.writerow(["Date", "Description", "Debit", "Credit", "Currency", "Reference", "Beneficiary"])
    for k, it in enumerate(items):
        amount = Decimal(it["amount"]) + (Decimal("15.00") if k == len(items) - 1 else Decimal("0"))  # the last one carries a bank fee
        rows.writerow([today.isoformat(), f"Transfer {it['end_to_end_id']}", amount, "", it["currency"], it["end_to_end_id"], it["creditor_name"]])
    rows.writerow([today.isoformat(), "Card terminal rent", "1250.00", "", "BDT", "TRM-8841", "Example Terminals Ltd"])
    with SessionLocal() as db:
        clerk = db.scalar(select(User).where(User.username == "nadia"))
        apply.import_statement(db, "demo-statement.csv", buf.getvalue().encode(), None, clerk.name if clerk else "Demo", clerk.id if clerk else None)
        print("demo statement", apply.reconcile(db))
        db.commit()


def send(files) -> list[str]:
    """Stores and queues each file the way the inbox does, so it works with public uploads off."""
    ids = []
    with SessionLocal() as db:
        for p in files:
            row = inbox.accept(db, p.name, p, "demo", None)
            print(f"{row['filename']:28} {row['status']:10} {row.get('error_code') or ''}")
            if row.get("document_id"):
                ids.append(row["document_id"])
    return ids


def wait(client, h, ids, timeout=900):
    end = time.time() + timeout
    left = ids
    while time.time() < end:
        left = [i for i in ids if client.get(f"/documents/{i}?detail=false", headers=h).json()["status"]
                in ("queued", "processing", "finalizing")]
        if not left:
            return
        time.sleep(2)
    raise TimeoutError(f"still processing after {timeout}s: {len(left)} documents")


if __name__ == "__main__":
    main()
