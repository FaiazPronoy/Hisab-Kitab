"""Uploads a small demo batch through the running API: a clean PDF, a
rotated scan, a corrupted PDF, a multi-invoice PDF, a wrong total, a
ledger workbook, purchase orders, a CSV register and two Bangladeshi VAT
invoices. Then it signs in as the demo approver,
approves two clean invoices so the payments screen has work, and sends one
more invoice from a known supplier with new bank details."""
import os
import random
import time
from pathlib import Path

import httpx
import openpyxl
from faker import Faker

from app.core.config import get_settings
from eval import degrade, generator
from scripts.create_user import ensure_user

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


def main(client=None, api_key=None):
    """client is any httpx-style client whose base URL ends in /api/v1. The
    command line talks to the running API over HTTP; the app's own "Load the
    demo" button passes a client that calls the app in the same process."""
    ensure_user("nadia", "Nadia Rahman", "clerk", "demo-clerk")
    ensure_user("farhan", "Farhan Hossain", "approver", "demo-approver", is_admin=True)
    if client is None:
        client = httpx.Client(base_url=os.environ.get("API_URL", "http://api:8000/api/v1"), timeout=300)
    h = {"X-API-Key": api_key or os.environ.get("API_KEY", "local-dev-key")}
    # rendered PDFs carry a timestamp, so a second upload would not be caught as a duplicate
    loaded = {d["filename"] for d in client.get("/documents?limit=200", headers=h).json()["items"]}
    if "three_invoices.pdf" in loaded:
        print("The demo data is already loaded; nothing to upload.")
        print("demo users: nadia / demo-clerk (clerk), farhan / demo-approver (approver)")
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
    csv = OUT / "register.csv"
    csv.write_text("Invoice No;Date;Supplier;Total;Currency\n" + "\n".join(
        f"{i['invoice_number']};{i['invoice_date']};{i['supplier_name']};{i['total'].replace('.', ',')};{i['currency']}" for i in invs[5:8]),
        encoding="cp1252")
    files.append(csv)
    files += demo_bangladesh()

    ids = send(client, h, files)
    wait(client, h, ids)

    tok = client.post("/auth/login", headers=h, json={"username": "farhan", "password": "demo-approver"}).json()["token"]
    boss = {**h, "Authorization": f"Bearer {tok}"}
    for name in ("inv0001.pdf", "inv0002.pdf"):
        doc = next(d for d in client.get("/documents?limit=50", headers=h).json()["items"] if d["filename"] == name)
        inv = client.get(f"/documents/{doc['id']}", headers=h).json()["invoices"][0]
        if inv["status"] != "needs_review":
            client.post(f"/invoices/{inv['id']}/approve", headers=boss, json={})

    # same supplier as inv0001, a new invoice number and a different IBAN
    again = {**invs[1], "invoice_number": invs[1]["invoice_number"] + "-B", "iban": generator.iban(rng)}
    p = OUT / "new_bank_details.pdf"
    generator.render(again, p)
    wait(client, h, send(client, h, [p]))
    print("demo users: nadia / demo-clerk (clerk), farhan / demo-approver (approver)")


def send(client, h, files):
    handles = [("files", (p.name, open(p, "rb"))) for p in files]
    r = client.post("/documents", files=handles, headers=h)
    for _, (_, fh) in handles:
        fh.close()
    for row in r.json():
        print(f"{row['filename']:28} {row['status']:10} {row.get('error_code') or ''}")
    return [row["document_id"] for row in r.json() if row.get("document_id")]


def wait(client, h, ids, timeout=900):
    end = time.time() + timeout
    while time.time() < end:
        left = [i for i in ids if client.get(f"/documents/{i}?detail=false", headers=h).json()["status"]
                in ("queued", "processing", "finalizing")]
        if not left:
            return
        time.sleep(2)
    print(f"still processing after {timeout}s: {len(left)} documents")


if __name__ == "__main__":
    main()
