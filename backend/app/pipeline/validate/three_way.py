"""Three-way match: the invoice against the purchase order's lines and the
goods actually received.

  PO_PRICE     an invoice line's unit price is above the price on the PO line
  GRN_SHORT    more has been billed for an item, over every invoice citing
               this PO, than the goods received notes say arrived
  GRN_MISSING  no receipt exists for this PO; a service order needs one too,
               entered by whoever saw the work done

A credit note takes its quantities off what was billed; a suspected copy is
not counted again.

Invoice lines are paired with PO lines by description using
the Hungarian algorithm (one PO line for one invoice line), so two similar
invoice lines cannot both claim the same ordered item. Received goods are
counted per PO line the same way. Nothing is flagged when the team has not
uploaded any PO lines or receipts at all, as with two-way PO matching.
Tolerances are in validation.yaml under three_way."""
from decimal import Decimal

import numpy as np
from rapidfuzz import fuzz
from scipy.optimize import linear_sum_assignment
from sqlalchemy import func, select

from app.core.config import validation_config
from app.db.models import Document, GoodsReceipt, GoodsReceiptLine, Invoice, LineItem, PurchaseOrderLine, ValidationResult
from app.pipeline.credit import is_credit
from app.pipeline.validate.po import norm_po
from app.pipeline.validate.rules import F


def similarity(a: str | None, b: str | None) -> int:
    return int(fuzz.token_sort_ratio((a or "").lower(), (b or "").lower()))


def pair(left: list[str], right: list[str], minimum: int) -> dict[int, int]:
    """left index -> right index, one to one, maximising description similarity."""
    if not left or not right:
        return {}
    cost = np.ones((len(left), len(right)))
    for i, a in enumerate(left):
        for j, b in enumerate(right):
            cost[i, j] = 1 - similarity(a, b) / 100
    rows, cols = linear_sum_assignment(cost)
    return {int(i): int(j) for i, j in zip(rows, cols) if (1 - cost[i, j]) * 100 >= minimum}


def received_per_po_line(po_lines: list[PurchaseOrderLine], grn_lines: list[GoodsReceiptLine], minimum: int) -> list[Decimal]:
    got = [Decimal("0")] * len(po_lines)
    descs = [p.description for p in po_lines]
    for g in grn_lines:
        best = max(range(len(descs)), key=lambda k: similarity(g.description, descs[k]), default=None)
        if best is not None and similarity(g.description, descs[best]) >= minimum:
            got[best] += g.quantity
    return got


def in_use(db) -> bool:
    return bool(db.scalar(select(func.count()).select_from(PurchaseOrderLine)) or db.scalar(select(func.count()).select_from(GoodsReceipt)))


def view(db, inv: Invoice) -> dict | None:
    """The three documents side by side, line by line, for the screen and for the checks."""
    key = norm_po(inv.po_number)
    if not key or not in_use(db):
        return None
    cfg = validation_config()["three_way"]
    po_lines = list(db.scalars(select(PurchaseOrderLine).where(PurchaseOrderLine.po_key == key).order_by(PurchaseOrderLine.id)))
    grns = list(db.scalars(select(GoodsReceipt).where(GoodsReceipt.po_key == key).order_by(GoodsReceipt.received_on, GoodsReceipt.id)))
    grn_lines = [ln for g in grns for ln in g.lines]
    received = received_per_po_line(po_lines, grn_lines, cfg["description_min"])
    # every invoice citing this PO, so billed quantities add up across invoices
    others = db.scalars(select(Invoice).join(Document).where(
        Invoice.id != inv.id, Invoice.po_number.is_not(None), Document.role.is_(None) | (Document.role == "invoices"))).all()
    copies = set(db.scalars(select(ValidationResult.invoice_id).where(
        ValidationResult.rule_code.in_(("DUP_INVOICE", "DUP_CONFLICT", "DUP_SUSPECTED")), ValidationResult.related_invoice_id == inv.id)))
    others = [o for o in others if norm_po(o.po_number) == key and o.id not in copies]
    billed = [Decimal("0")] * len(po_lines)
    for o in [inv, *others]:
        sign = -1 if is_credit(o) else 1  # goods credited were not billed in the end
        items = list(db.scalars(select(LineItem).where(LineItem.invoice_id == o.id).order_by(LineItem.idx)))
        for i, j in pair([x.description or "" for x in items], [p.description for p in po_lines], cfg["description_min"]).items():
            billed[j] += sign * abs(items[i].quantity or Decimal("0"))
    mine = list(inv.line_items)
    matched = pair([x.description or "" for x in mine], [p.description for p in po_lines], cfg["description_min"])
    rows = []
    for i, li in enumerate(mine):
        j = matched.get(i)
        p = po_lines[j] if j is not None else None
        rows.append({
            "invoice": {"description": li.description, "quantity": li.quantity, "unit_price": li.unit_price},
            "po": {"description": p.description, "quantity": p.quantity, "unit_price": p.unit_price} if p else None,
            "received": received[j] if p is not None and grns else None,
            "billed_all_invoices": billed[j] if p is not None else None,
        })
    return {"po_number": inv.po_number, "po_lines": len(po_lines), "receipts": [
        {"grn_number": g.grn_number, "received_on": g.received_on, "source": g.source} for g in grns], "rows": rows}


def find(db, inv: Invoice) -> list[dict]:
    v = view(db, inv)
    if v is None:
        return []
    cfg = validation_config()["three_way"]
    out = []
    if not v["receipts"] and not is_credit(inv):  # a credit note brings no goods
        out.append(F("GRN_MISSING", "error", "po_number", "No goods received note exists for this purchase order, so nothing shows the goods arrived.",
                     actual=inv.po_number))
    price_pct, price_abs, qty_abs = (Decimal(str(cfg[k])) for k in ("price_pct", "price_abs", "qty_abs"))
    for i, r in enumerate(v["rows"]):
        po, li = r["po"], r["invoice"]
        if po is None:
            continue
        if li["unit_price"] is not None and po["unit_price"] is not None:
            allowed = po["unit_price"] * (1 + price_pct) + price_abs
            if li["unit_price"] > allowed:
                out.append(F("PO_PRICE", "error", f"line_items[{i}].unit_price",
                             f"Line {i + 1}: billed above the purchase order price.", expected=po["unit_price"], actual=li["unit_price"]))
        if r["received"] is not None and r["billed_all_invoices"] is not None and r["billed_all_invoices"] > r["received"] + qty_abs:
            out.append(F("GRN_SHORT", "error", f"line_items[{i}].quantity",
                         f"Line {i + 1}: more has been billed than was received, over every invoice on this purchase order.",
                         expected=r["received"], actual=r["billed_all_invoices"]))
    return out
