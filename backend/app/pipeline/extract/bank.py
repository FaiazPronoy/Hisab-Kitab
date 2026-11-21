"""Payment details printed on the invoice. Found by pattern in code, so like
every other value they come with the line they were read from. An IBAN must
pass its mod-97 check; a bare account number needs a label in front of it."""
import re

IBAN = re.compile(r"\b([A-Z]{2}\d{2}(?:\s?[A-Z0-9]{4}){2,7}(?:\s?[A-Z0-9]{1,4})?)\b")
ACCOUNT = re.compile(r"(?:account\s*(?:no\.?|number|#)|a/c\s*(?:no\.?)?|acct\.?)\s*[:#.]?\s*(\d[\d\s-]{5,22}\d)", re.I)


def iban_ok(raw: str) -> bool:
    s = re.sub(r"\s+", "", raw).upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", s):
        return False
    digits = "".join(str(int(c, 36)) for c in s[4:] + s[:4])
    return int(digits) % 97 == 1


def find_bank(lines: list[dict]) -> dict | None:
    for ln in lines:
        text = ln.get("text") or ""
        for m in IBAN.finditer(text):
            if iban_ok(m.group(1)):
                return _rec(re.sub(r"\s+", "", m.group(1)).upper(), "iban", ln, m.group(0))
        m = ACCOUNT.search(text)
        if m:
            return _rec(re.sub(r"[\s-]+", "", m.group(1)), "account", ln, m.group(0))
    return None


def _rec(value, kind, ln, quote):
    p = re.match(r"P(\d+):", ln.get("id") or "")
    return {"value": value, "kind": kind, "quote": quote, "line_id": ln.get("id"), "bbox": ln.get("bbox"),
            "page": int(p.group(1)) if p else None}


def mask(acct: str | None) -> str:
    return "" if not acct else ("..." + acct[-4:] if len(acct) > 4 else acct)


# Bangladesh: the 13 digit Business Identification Number (BIN) is the VAT
# registration number on every VAT invoice. A Mushak 6.3 shows the seller's
# BIN first and the buyer's BIN later, so a line labelled for the buyer is skipped.
BIN_LABEL = re.compile(
    r"(?:\bBIN\b|বিআইএন|VAT\s*Reg(?:istration)?\.?\s*(?:No\.?|Number)?)\s*(?:No\.?)?\s*[:#.]?\s*([\d০-৯][\d০-৯\s-]{7,22}[\d০-৯])", re.I)
BUYER = re.compile(r"buyer|customer|purchaser|bill\s*to|ক্রেতা", re.I)
MUSHAK = re.compile(r"mushak\s*[-‑]?\s*6\.3|মূসক\s*[-‑]?\s*৬\.৩", re.I)


def find_bin(lines: list[dict]) -> dict | None:
    """The seller's BIN with the line it came from. The value keeps every
    digit found, so a wrong length is reported by a check, not hidden."""
    from app.pipeline.extract.normalize import ascii_digits
    for ln in lines:
        text = ln.get("text") or ""
        for m in BIN_LABEL.finditer(text):
            if BUYER.search(text[:m.start()][-30:]):
                continue
            digits = re.sub(r"\D", "", ascii_digits(m.group(1)))
            return _rec(digits, "bin", ln, m.group(0))
    return None


def is_mushak(text: str) -> bool:
    return bool(MUSHAK.search(text or ""))
