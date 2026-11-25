"""Purchase order lines and goods received notes from a spreadsheet, the way a
store keeper or a buyer exports them. Each row keeps the file and row it came
from, so every quantity can be traced back."""
import re
from datetime import date
from decimal import Decimal

from app.pipeline.extract.normalize import parse_amount, parse_currency, parse_date
from app.pipeline.reconcile.statements import StatementError
from app.pipeline.validate.po import norm_po

SYNONYMS = {
    "po_number": ["po", "po no", "po number", "purchase order", "purchase order no", "order no", "order number"],
    "grn_number": ["grn", "grn no", "grn number", "receipt no", "receipt number", "challan no", "delivery challan"],
    "supplier_name": ["supplier", "vendor", "supplier name", "vendor name"],
    "description": ["item", "description", "product", "material", "goods", "item description"],
    "quantity": ["qty", "quantity", "ordered qty", "order qty", "received qty", "qty received", "quantity received"],
    "unit_price": ["unit price", "price", "rate", "unit rate"],
    "currency": ["currency", "ccy"],
    "received_on": ["date", "received", "received on", "receipt date", "grn date"],
}
NEEDS = {"po_lines": {"po_number", "description", "quantity"}, "grns": {"po_number", "grn_number", "description", "quantity"}}


def _norm(v) -> str:
    return re.sub(r"[^a-z ]+", " ", str(v or "").lower()).strip()


def parse(rows: list[list], kind: str, filename: str, day_first: bool = True) -> list[dict]:
    """One dict per data row: the fields of NEEDS[kind] and the rest when present."""
    for h, header in enumerate(rows[:15]):
        names = [_norm(c) for c in header]
        cols = {}
        for f, words in SYNONYMS.items():
            for i, n in enumerate(names):
                if n in words and i not in cols.values():
                    cols[f] = i
                    break
        if NEEDS[kind] <= set(cols):
            break
    else:
        need = ", ".join(sorted(NEEDS[kind]))
        raise StatementError(f"No header row with these columns was found: {need}.")
    out = []
    for r, row in enumerate(rows[h + 1:], start=h + 2):
        def cell(f):
            i = cols.get(f)
            return row[i] if i is not None and i < len(row) else None
        qty = parse_amount(cell("quantity"))
        if not cell("po_number") or not cell("description") or qty is None:
            continue
        rec = {"po_number": str(cell("po_number")).strip(), "po_key": norm_po(cell("po_number")), "description": str(cell("description")).strip(),
               "quantity": Decimal(qty), "supplier_name": (str(cell("supplier_name")).strip() if cell("supplier_name") else None),
               "source": f"{filename} row {r}"[:160]}
        if kind == "po_lines":
            price = parse_amount(cell("unit_price"))
            rec["unit_price"] = Decimal(price) if price is not None else None
            rec["currency"] = parse_currency(str(cell("currency") or ""))[0]
        else:
            rec["grn_number"] = str(cell("grn_number")).strip()
            got = cell("received_on")
            rec["received_on"] = got if isinstance(got, date) else parse_date(got, day_first)[0]
        out.append(rec)
    if not out:
        raise StatementError("The file has a header but no rows with a PO number, an item and a quantity.")
    return out
