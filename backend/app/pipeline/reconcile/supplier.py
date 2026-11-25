"""A supplier's statement of account against our books for that supplier.

The statement is read with the same parser as a bank statement
(statements.parse_table, from a sheet or from the text lines of a digital
PDF). Seen from the supplier, a debit is an invoice it sent us and a credit
is a payment or a credit note it received or gave. Invoices are matched with
the same ledger rules as the payment ledger (engine.match_ledger: number
first, then supplier, amount and date, never a guess). Payments and credit
notes are matched by reference, then by exact amount. What comes out is what
is missing on either side and what differs."""
import re
from decimal import Decimal

from app.pipeline.extract.normalize import norm_invoice_number
from app.pipeline.reconcile import statements
from app.pipeline.reconcile.engine import item, match_ledger

TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9/\-_.]{1,40}")
AMOUNT_WORD = re.compile(r"[-(]?[৳$€£]?\d[\d,]*\.\d{2}\)?(?:\s*(?:Dr|Cr))?", re.I)
REFERENCE_WORDS = ["invoice no", "invoice number", "document no", "doc no", "ref no", "reference", "ref", "voucher no", "bill no"]


def mapping_for(rows: list[list]) -> dict | None:
    """A supplier statement names its document column differently from a bank; find it."""
    for header in rows[:20]:
        names = [statements._norm_header(c) for c in header]
        if any(n in statements.SYNONYMS["booking_date"] for n in names):
            ref = next((header[i] for i, n in enumerate(names) if n in REFERENCE_WORDS), None)
            out = {}
            for f, words in (("booking_date", statements.SYNONYMS["booking_date"]), ("debit", statements.SYNONYMS["debit"]),
                             ("credit", statements.SYNONYMS["credit"]), ("amount", statements.SYNONYMS["amount"]),
                             ("description", ["description", "particulars", "details", "narration"]), ("currency", ["currency", "ccy"])):
                hit = next((header[i] for i, n in enumerate(names) if n in words), None)
                if hit is not None:
                    out[f] = hit
            if ref is not None:
                out["bank_reference"] = ref
            if "debit" in out or "amount" in out:
                return out
    return None


def _lines_of(words: list[dict]) -> list[list[dict]]:
    """Words of one page grouped into printed lines by their height on the page."""
    out: list[list[dict]] = []
    for w in sorted(words, key=lambda w: (round(w["y0"], 3), w["x0"])):
        if out and abs(out[-1][0]["y0"] - w["y0"]) < 0.006:
            out[-1].append(w)
        else:
            out.append([w])
    return [sorted(ln, key=lambda w: w["x0"]) for ln in out]


def rows_from_pdf_words(pages: list[list[dict]]) -> list[list]:
    """A table from a digital PDF: the header line (the first one with a date
    column) says where each column sits; every later word goes to the column
    whose centre is nearest, so an empty debit or credit stays empty."""
    lines = [ln for words in pages for ln in _lines_of(words)]
    for h, ln in enumerate(lines):
        if any(w["t"].lower().strip(":") == "date" for w in ln):
            break
    else:
        return []
    cells, cur = [], [lines[h][0]]
    for w in lines[h][1:]:
        if w["x0"] - cur[-1]["x1"] > 0.015:  # a wide gap starts the next column heading
            cells.append(cur)
            cur = [w]
        else:
            cur.append(w)
    cells.append(cur)
    starts = [c[0]["x0"] for c in cells]
    ends = [c[-1]["x1"] for c in cells]
    rows = [[" ".join(w["t"] for w in c) for c in cells]]
    for ln in lines[h + 1:]:
        row: list = [[] for _ in cells]
        for w in ln:
            if AMOUNT_WORD.fullmatch(w["t"]):
                # figures are set flush right under their heading
                k = min(range(len(cells)), key=lambda i: abs(ends[i] - w["x1"]))
            else:
                # words are set flush left: the last column that starts before the word
                k = max([i for i in range(len(cells)) if starts[i] <= w["x0"] + 0.005] or [0])
            row[k].append(w["t"])
        rows.append([" ".join(c) or None for c in row])
    return rows


def _numbers(text: str) -> set[str]:
    return {n for n in (norm_invoice_number(t) for t in TOKEN.findall(text or "")) if n}


def reconcile(parsed: statements.Parsed, ours: list[dict], payments: list[dict], credits: list[dict],
              supplier_norm: str, currency: str | None) -> list[dict]:
    """ours: our invoices for the supplier, as engine records. payments: our
    confirmed payments {ref, amount, end_to_end_id, invoice_number}. credits:
    our credit notes as engine records. Returns reconciliation items."""
    theirs_invoices, theirs_money = [], []
    for k, ln in enumerate(parsed.lines):
        text = " ".join(x for x in (ln.bank_reference, ln.description) if x)
        ref = {"statement_line": k + 1, "date": str(ln.booking_date) if ln.booking_date else None, "text": text[:140]}
        number = norm_invoice_number(ln.bank_reference) if ln.bank_reference else None
        if not number:
            found = _numbers(ln.description or "")
            number = next(iter(found)) if len(found) == 1 else None
        rec = {"invoice_number": ln.bank_reference or number, "invoice_number_norm": number, "supplier_norm": supplier_norm,
               "supplier_name": None, "invoice_date": ln.booking_date, "currency": ln.currency or currency,
               "total": abs(ln.amount), "ref": ref, "text": text}
        # the supplier debits us with an invoice and credits us with a payment or a credit note
        (theirs_invoices if ln.amount < 0 else theirs_money).append(rec)

    out = match_ledger(ours, theirs_invoices)

    used_pay, used_credit = set(), set()
    for rec in theirs_money:
        nums = _numbers(rec["text"]) | ({rec["invoice_number_norm"]} if rec["invoice_number_norm"] else set())
        hit = next((c for c in credits if c["ref"]["invoice_id"] not in used_credit and c.get("invoice_number_norm") in nums), None)
        kind = "credit_note"
        if hit is None:
            hit = next((p for p in payments if p["ref"]["payment_id"] not in used_pay and
                        (p["end_to_end_id"] in rec["text"] or (p.get("invoice_number_norm") and p["invoice_number_norm"] in nums))), None)
            kind = "payment"
        if hit is None:
            exact = [p for p in payments if p["ref"]["payment_id"] not in used_pay and p["total"] == rec["total"]]
            hit, kind = (exact[0], "payment") if len(exact) == 1 else (None, kind)
        if hit is None:
            out.append(item("missing_in_our_books", "error", None, rec, "total"))
            continue
        if kind == "credit_note":
            used_credit.add(hit["ref"]["invoice_id"])
        else:
            used_pay.add(hit["ref"]["payment_id"])
        if hit["total"] != rec["total"]:
            out.append(item(f"{kind}_amount_mismatch", "error", hit, rec, "total", hit["total"] - rec["total"]))
        else:
            out.append(item(f"{kind}_matched", "info", hit, rec, "total"))
    for p in payments:
        if p["ref"]["payment_id"] not in used_pay:
            out.append(item("payment_not_on_statement", "warning", p, None, "total"))
    for c in credits:
        if c["ref"]["invoice_id"] not in used_credit:
            out.append(item("credit_note_not_on_statement", "warning", c, None, "total"))
    return out


def as_money(v) -> Decimal:
    return Decimal(v).quantize(Decimal("0.01"))
