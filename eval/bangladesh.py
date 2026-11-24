"""Bangladeshi invoices, scored on their own.

Three kinds, written the way local suppliers print them:
- mushak: a Mushak 6.3 VAT invoice ("challan") with the seller's and buyer's
  13 digit BIN, a VAT rate of 15% or a reduced rate, taka in lakh grouping
- tk: a commercial invoice with "Tk" amounts in lakh grouping
- bangla: amounts and dates in Bangla digits with the ৳ sign (needs a font
  with Bengali glyphs; without one these are left out and the report says so)

Some invoices carry a planted problem a Bangladeshi AP clerk should catch:
VAT at a rate the law does not have, a Mushak 6.3 without the seller's BIN, a
BIN with a digit missing, or a wrong total.

python -m eval.bangladesh --out eval/generated/bd   (writes the PDFs and labels only)"""
import argparse
import json
import random
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from eval.generator import money

KINDS = ["mushak", "tk", "bangla"]
RATES = [Decimal("0.15"), Decimal("0.15"), Decimal("0.15"), Decimal("0.10"), Decimal("0.075"), Decimal("0.05")]
FIRST = ["Karnaphuli", "Shapla", "Padma", "Meghna", "Jamuna", "Surma", "Teesta", "Sundarban", "Bengal", "Rupsha",
         "Dhaleshwari", "Madhumati", "Shitalakshya", "Kushiara", "Buriganga"]
SECOND = ["Traders", "Packaging", "Paper Mills", "Steel Works", "Textiles", "Agro Foods", "Printing Press",
          "Electricals", "Pharma", "Logistics", "Chemicals", "Plastics"]
BUYERS = ["Gulshan Garments Ltd", "Mirpur Knitwear Ltd", "Tejgaon Foods Ltd", "Motijheel Holdings Ltd",
          "Uttara Builders Ltd", "Chattogram Exports Ltd"]
PRODUCTS = ["Corrugated cartons", "Printing paper A4 (ream)", "MS rod 12mm (ton)", "Cotton yarn (kg)", "Poly bags",
            "Diesel generator service", "Cement (bag)", "Electric cable 2.5 rm", "Office furniture", "Courier service",
            "Security service (month)", "Jute sacks", "Packing tape", "Pallet hire"]
EXPECT = {"wrong_vat_rate": "VAT_RATE_BD", "missing_bin": "BIN_MISSING", "short_bin": "BIN_INVALID", "wrong_total": "TOTAL_MATH"}
BN = str.maketrans("0123456789", "০১২৩৪৫৬৭৮৯")
FONT_PATHS = [
    "/usr/share/fonts/truetype/noto/NotoSansBengali-Regular.ttf",
    "/usr/share/fonts/truetype/lohit-bengali/Lohit-Bengali.ttf",
    "/usr/share/fonts/truetype/fonts-beng-extra/MuktiNarrow.ttf",
    # the name fonts-beng-extra 3.6 (the Docker image) actually ships
    "/usr/share/fonts/truetype/fonts-beng-extra/Mukti.ttf",
    "C:/Windows/Fonts/Nirmala.ttc",
    "C:/Windows/Fonts/vrinda.ttf",
]


def bengali_font() -> str | None:
    for p in FONT_PATHS:
        if Path(p).exists():
            try:
                pdfmetrics.registerFont(TTFont("Bengali", p, subfontIndex=0))
                return "Bengali"
            except Exception:
                continue
    return None


def lakh(v) -> str:
    """1,25,000.00: the last three digits, then groups of two."""
    d = Decimal(v)
    whole, frac = f"{abs(d):.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        groups = []
        while len(head) > 2:
            groups.insert(0, head[-2:])
            head = head[:-2]
        if head:
            groups.insert(0, head)
        whole = ",".join(groups + [tail])
    return f"-{whole}.{frac}" if d < 0 else f"{whole}.{frac}"


def bin13(rng) -> str:
    return "00" + "".join(str(rng.randint(0, 9)) for _ in range(11))


def make(rng: random.Random, i: int, kind: str) -> dict:
    items = []
    for _ in range(rng.randint(1, 6)):
        qty = Decimal(rng.choice([1, 2, 5, 10, 20, 50, 100]))
        price = money(rng.uniform(80, 45000))
        items.append({"description": rng.choice(PRODUCTS), "quantity": str(qty), "unit_price": str(price),
                      "amount": str(money(qty * price))})
    sub = sum((Decimal(it["amount"]) for it in items), Decimal(0))
    rate = rng.choice(RATES) if kind == "mushak" else Decimal("0.15")
    tax = money(sub * rate)
    d = date(2026, 1, 1) + timedelta(days=rng.randint(0, 290))
    number = f"CH-{d.year}-{rng.randint(100, 99999):05d}" if kind == "mushak" else f"INV-{rng.randint(1000, 99999)}"
    return {
        "id": f"bd{i:03d}", "layout": kind, "doc_type": "invoice", "invoice_number": number,
        "invoice_date": d.isoformat(), "due_date": (d + timedelta(days=rng.choice([15, 30, 45]))).isoformat(),
        "supplier_name": f"{rng.choice(FIRST)} {rng.choice(SECOND)} Ltd", "customer_name": rng.choice(BUYERS),
        "currency": "BDT", "subtotal": str(sub), "tax": str(tax), "total": str(sub + tax), "tax_rate": str(rate),
        "supplier_bin": bin13(rng) if kind == "mushak" or rng.random() < 0.5 else None,
        "buyer_bin": bin13(rng) if kind == "mushak" else None,
        "line_items": items, "planted": None, "discount": None, "shipping": None,
    }


def plant(rng: random.Random, inv: dict, k: str):
    if k == "wrong_vat_rate":
        # 12% is not a Bangladesh VAT rate; the arithmetic still adds up
        tax = money(Decimal(inv["subtotal"]) * Decimal("0.12"))
        inv.update(tax=str(tax), total=str(Decimal(inv["subtotal"]) + tax), tax_rate="0.12")
    elif k == "missing_bin":
        inv["supplier_bin"] = None
    elif k == "short_bin":
        inv["supplier_bin"] = inv["supplier_bin"][:12]
    elif k == "wrong_total":
        inv["printed_total"] = str(money(Decimal(inv["total"]) + Decimal(rng.choice([100, 1000, 10]))))
    inv["planted"] = k


def draw(c: canvas.Canvas, inv: dict, bn_font: str | None):
    W, H = A4
    kind = inv["layout"]
    bangla = kind == "bangla"

    def num(s: str) -> str:
        return s.translate(BN) if bangla else s

    def amount(v) -> str:
        return ("৳" + num(lakh(v))) if bangla else (f"Tk {lakh(v)}" if kind == "tk" else lakh(v))

    def text(x, y, s, size=10, bold=False, right=False, digits=False):
        latin = "Helvetica-Bold" if bold else "Helvetica"
        if not (digits and bangla and bn_font):
            c.setFont(latin, size)
            (c.drawRightString if right else c.drawString)(x, y, s)
            return
        # a printed label such as "Date:" stays in a Latin font; only the Bangla
        # part uses the Bengali font, which may have no Latin letters at all
        cut = next((i for i, ch in enumerate(s) if not ch.isascii()), len(s))
        head, tail = s[:cut], s[cut:]
        head_w = c.stringWidth(head, latin, size)
        x0 = x - head_w - c.stringWidth(tail, bn_font, size) if right else x
        c.setFont(latin, size)
        c.drawString(x0, y, head)
        c.setFont(bn_font, size)
        c.drawString(x0 + head_w, y, tail)

    def dmy(iso):
        d = date.fromisoformat(iso)
        return num(d.strftime("%d-%m-%Y" if bangla else "%d/%m/%Y"))

    y = H - 60
    text(50, y, inv["supplier_name"], 16, bold=True)
    text(W - 50, y, "MUSHAK-6.3  TAX INVOICE" if kind == "mushak" else "INVOICE", 14, bold=True, right=True)
    y -= 18
    text(50, y, "House 12, Road 7, Dhaka 1212", 9)
    if inv.get("supplier_bin"):
        y -= 13
        text(50, y, f"BIN: {inv['supplier_bin']}", 9)
    y -= 26
    label = "Challan No" if kind == "mushak" else "Invoice No"
    text(50, y, f"{label}: {inv['invoice_number']}")
    text(W - 50, y, f"Date: {dmy(inv['invoice_date'])}", right=True, digits=True)
    y -= 16
    text(W - 50, y, f"Due Date: {dmy(inv['due_date'])}", right=True, digits=True)
    text(50, y, f"Buyer: {inv['customer_name']}")
    if inv.get("buyer_bin"):
        y -= 14
        text(50, y, f"Buyer BIN: {inv['buyer_bin']}")
    y -= 14
    text(50, y, "Currency: BDT")
    y -= 30
    cols = [50, 300, 380, 470]
    unit = "Amount (Tk)" if not bangla else "Amount"
    for x, h in zip(cols, ["Description", "Qty", "Unit Price", unit]):
        text(x, y, h, bold=True)
    y -= 18
    for it in inv["line_items"]:
        text(cols[0], y, it["description"])
        text(cols[1], y, num(it["quantity"]), digits=True)
        text(cols[2], y, num(lakh(it["unit_price"])), digits=True)
        text(cols[3], y, num(lakh(it["amount"])), digits=True)
        y -= 16
    y -= 14
    pct = f"{Decimal(inv['tax_rate']) * 100:.2f}".rstrip("0").rstrip(".")
    rows = [("Taxable value" if kind == "mushak" else "Subtotal", inv["subtotal"]), (f"VAT {pct}%", inv["tax"]),
            ("Total payable" if kind == "mushak" else "Total", inv.get("printed_total") or inv["total"])]
    for k, v in rows:
        text(cols[2] - 40, y, k, bold=k.startswith("Total"))
        text(cols[3], y, amount(v), bold=k.startswith("Total"), digits=True)
        y -= 16
    text(50, 74, "Pay to: Sonali Bank, Motijheel branch, A/C No 0123456789012", 8)
    text(50, 60, "This is a computer generated invoice.", 8)
    c.showPage()


def build(out: Path, seed: int = 11, per_kind: int = 12) -> tuple[list[dict], bool]:
    """Returns (labels, bangla_digits_included)."""
    rng = random.Random(seed)
    font = bengali_font()
    kinds = [k for k in KINDS if k != "bangla" or font]
    invs = [make(rng, i, k) for i, k in enumerate(k for k in kinds for _ in range(per_kind))]
    for inv in rng.sample(invs, len(invs) // 4):
        options = ["wrong_vat_rate", "wrong_total"]
        if inv["layout"] == "mushak":
            options += ["missing_bin", "short_bin"]
        elif inv["supplier_bin"]:
            options += ["short_bin"]
        plant(rng, inv, rng.choice(options))
    rng.shuffle(invs)
    out.mkdir(parents=True, exist_ok=True)
    cut = int(len(invs) * 0.3)
    labels = []
    for k, inv in enumerate(invs):
        inv["split"] = "dev" if k < cut else "test"
        p = out / f"{inv['id']}.pdf"
        c = canvas.Canvas(str(p), pagesize=A4)
        draw(c, inv, font)
        c.save()
        labels.append({**inv, "file": p.name})
    (out / "labels.jsonl").write_text("\n".join(json.dumps(x, ensure_ascii=False) for x in labels), encoding="utf-8")
    return labels, font is not None


def run(client, h, gen_dir: Path, seed: int = 11) -> dict:
    """Uploads every Bangladeshi invoice and scores the test split."""
    from eval import scorer
    labels, with_bangla = build(gen_dir / "bd", seed)
    rows = []
    for lab in labels:
        with open(gen_dir / "bd" / lab["file"], "rb") as f:
            r = client.post("/api/v1/documents", files=[("files", (lab["file"], f))], headers=h)
        body = r.json()[0] if r.status_code == 202 else {}
        inv = None
        if body.get("document_id"):
            d = client.get(f"/api/v1/documents/{body['document_id']}", headers=h).json()
            if d.get("invoices"):
                inv = client.get(f"/api/v1/invoices/{d['invoices'][0]['id']}", headers=h).json()
        rows.append((lab, inv))
    test = [(lab, inv) for lab, inv in rows if lab["split"] == "test"]
    clean = [(lab, inv) for lab, inv in test if not lab["planted"]]
    out = {"n": len(test), "bangla_digits_included": with_bangla,
           "extraction": scorer.score_extraction(clean), "by_kind": {}, "planted": {}, "false_alarms": {}}
    for kind in KINDS:
        part = [(lab, inv) for lab, inv in clean if lab["layout"] == kind]
        if part:
            ex = scorer.score_extraction(part)
            out["by_kind"][kind] = {"n": len(part), "macro_f1": ex["macro_f1"], "all_key_fields_correct": ex["all_key_fields_correct"]}
    bins = [(lab, inv) for lab, inv in clean if lab.get("supplier_bin")]
    out["bin"] = {"n": len(bins), "right": sum((inv or {}).get("supplier_bin") == lab["supplier_bin"] for lab, inv in bins)}
    for lab, inv in test:
        if not lab["planted"]:
            continue
        p = out["planted"].setdefault(lab["planted"], {"n": 0, "caught": 0, "rule": EXPECT[lab["planted"]]})
        p["n"] += 1
        codes = {f["rule_code"] for f in (inv or {}).get("findings_list", [])}
        p["caught"] += EXPECT[lab["planted"]] in codes
    bd_rules = {"VAT_RATE_BD", "BIN_MISSING", "BIN_INVALID"}
    flagged = [lab["id"] for lab, inv in clean if bd_rules & {f["rule_code"] for f in (inv or {}).get("findings_list", [])}]
    out["false_alarms"] = {"n_clean": len(clean), "flagged": len(flagged)}
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="eval/generated/bd")
    a = ap.parse_args()
    labs, bn = build(Path(a.out))
    print(len(labs), "invoices", "with" if bn else "without", "Bangla digits")
