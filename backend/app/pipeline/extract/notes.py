"""Credit notes and debit notes. A credit note lowers what is owed to the
supplier; a debit note raises it. In Bangladesh they are Mushak 6.7 and
Mushak 6.8 (VAT and SD Rules 2016; ICAB tax compliance manual, VAT part,
pages 45 and 56), and each must name the original tax invoice it corrects,
so that reference is read from the page, with its line, like a BIN."""
import re

from app.pipeline.extract.bank import _rec

CREDIT = re.compile(r"credit\s*note|mushak\s*[-‑]?\s*6\.7\b|মূসক\s*[-‑]?\s*৬\.৭|ক্রেডিট\s*নোট", re.I)
DEBIT = re.compile(r"debit\s*note|mushak\s*[-‑]?\s*6\.8\b|মূসক\s*[-‑]?\s*৬\.৮|ডেবিট\s*নোট", re.I)
ORIGINAL = re.compile(
    r"(?:original|against|relevant|corrects?|ref(?:erence)?\.?)\s+(?:tax\s+)?invoice\s*(?:no\.?|number|#)?\s*[:#.]?\s*"
    r"([A-Z0-9][A-Z0-9/\-_.]{1,40}[A-Z0-9])|মূল\s*চালান\s*(?:নং|নম্বর)?\s*[:#.]?\s*([A-Z0-9০-৯][A-Z0-9০-৯/\-]{1,40})", re.I)


def kind(lines: list[dict], number: str | None, model_says: str) -> str:
    """credit_note, debit_note, or what the model said. A title in the first ten
    lines wins (an invoice's terms may mention credit notes further down);
    then a CN- or DN- number."""
    head = " ".join(ln.get("text") or "" for ln in lines[:10])
    if CREDIT.search(head):
        return "credit_note"
    if DEBIT.search(head):
        return "debit_note"
    n = (number or "").upper()
    if n.startswith("CN-") or n.startswith("CN/"):
        return "credit_note"
    if n.startswith("DN-") or n.startswith("DN/"):
        return "debit_note"
    return model_says


def find_original(lines: list[dict]) -> dict | None:
    """The invoice number a note corrects, with the line it was read from."""
    for ln in lines:
        m = ORIGINAL.search(ln.get("text") or "")
        if m:
            return _rec((m.group(1) or m.group(2)).strip(), "original_invoice", ln, m.group(0))
    return None
