"""Payment terms printed on an invoice: "Net 30", "2/10 Net 30" (2% off if paid
within 10 days, otherwise due in 30), "Payment within 30 days". Read by
pattern with the line they came from, like a BIN or an IBAN. A due date
worked out from them is kept apart from a due date printed on the page,
because only printed values count as read."""
import re
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal

from app.pipeline.extract.bank import _rec

DISCOUNT = re.compile(r"\b(\d{1,2}(?:\.\d{1,2})?)\s*%?\s*/\s*(\d{1,3})\s*,?\s*n(?:et)?\s*/?\s*(\d{1,3})\b", re.I)
NET = re.compile(r"\bnet\s*(\d{1,3})\b(?:\s*days)?", re.I)
WITHIN = re.compile(r"\b(?:payment|payable|due)\s+(?:is\s+)?(?:due\s+)?within\s+(\d{1,3})\s+days\b", re.I)


def find(lines: list[dict]) -> dict | None:
    """{net_days, discount_pct, discount_days} plus the quote and line, or None."""
    for ln in lines:
        text = ln.get("text") or ""
        m = DISCOUNT.search(text)
        if m and 0 < Decimal(m.group(1)) < 30 and int(m.group(2)) < int(m.group(3)):
            rec = _rec(m.group(0).strip(), "terms", ln, m.group(0).strip())
            return {**rec, "net_days": int(m.group(3)), "discount_pct": m.group(1), "discount_days": int(m.group(2))}
    for ln in lines:
        text = ln.get("text") or ""
        m = NET.search(text) or WITHIN.search(text)
        if m and 0 < int(m.group(1)) <= 180:
            rec = _rec(m.group(0).strip(), "terms", ln, m.group(0).strip())
            return {**rec, "net_days": int(m.group(1)), "discount_pct": None, "discount_days": None}
    return None


def due_from_terms(invoice_date: date | None, terms: dict | None) -> date | None:
    if not invoice_date or not terms or not terms.get("net_days"):
        return None
    return invoice_date + timedelta(days=int(terms["net_days"]))


def discount(invoice_date: date | None, total: Decimal | None, terms: dict | None, today: date) -> dict | None:
    """The early-payment discount still open today: its last day and the money it saves."""
    if not invoice_date or total is None or not terms or not terms.get("discount_pct"):
        return None
    deadline = invoice_date + timedelta(days=int(terms["discount_days"]))
    if deadline < today:
        return None
    saved = (abs(total) * Decimal(str(terms["discount_pct"])) / 100).quantize(Decimal("0.01"), ROUND_HALF_UP)
    return {"pct": str(terms["discount_pct"]), "deadline": deadline.isoformat(), "saves": f"{saved:.2f}",
            "days_left": (deadline - today).days}
