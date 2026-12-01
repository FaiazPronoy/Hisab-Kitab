"""Purchase order lines and goods received notes, for the three-way match:
upload them as a spreadsheet, or enter a receipt by hand. Invoices that cite
the purchase order are checked again at once."""
import tempfile
import uuid
from datetime import date
from decimal import Decimal
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import Actor, get_actor, uploads_on
from app.core.config import get_settings
from app.db.models import Document, GoodsReceipt, GoodsReceiptLine, Invoice, PurchaseOrderLine
from app.db.session import get_db
from app.pipeline import procurement, sheets
from app.pipeline.ingest import IngestError
from app.pipeline.process import revalidate, sync_doc_status
from app.pipeline.reconcile.statements import StatementError
from app.pipeline.validate import three_way
from app.pipeline.validate.po import norm_po

router = APIRouter(tags=["three-way match"])
MAX_VALUE = Decimal("1e12")  # fits NUMERIC(18,4) with room for sums


def recheck(db, keys: set[str]) -> int:
    """Every unapproved invoice citing one of these purchase orders is checked again."""
    n = 0
    invs = db.scalars(select(Invoice).join(Document).where(
        Invoice.po_number.is_not(None), Invoice.status != "approved", Document.role.is_(None) | (Document.role == "invoices"))).all()
    for inv in invs:
        if norm_po(inv.po_number) in keys:
            revalidate(db, inv, pages_failed=inv.document.pages_failed)
            sync_doc_status(inv.document)
            n += 1
    return n


def _rows(filename: str, data: bytes) -> list[list]:
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(422, f"The file is larger than {s.max_upload_mb} MB.")
    name = filename.lower()
    if name.endswith(".csv"):
        return sheets.read_csv(data, s.max_sheet_rows)[0].rows
    if name.endswith(".xlsx"):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "upload.xlsx"
            p.write_bytes(data)
            return sheets.read_xlsx(p, s.max_sheet_rows)[0].rows
    raise HTTPException(422, "Upload a CSV or an XLSX file.")


@router.post("/procurement/upload", status_code=201, dependencies=[Depends(uploads_on)])
def upload(kind: str = Form(...), file: UploadFile = File(...), db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    """kind: po_lines or grns."""
    if kind not in ("po_lines", "grns"):
        raise HTTPException(422, "kind must be po_lines or grns.")
    name = file.filename or "upload"
    try:
        recs = procurement.parse(_rows(name, file.file.read(get_settings().max_upload_mb * 1024 * 1024 + 1)), kind, name)
    except StatementError as e:
        raise HTTPException(422, str(e))
    except IngestError as e:
        raise HTTPException(422, e.message)
    if any(abs(r["quantity"]) >= MAX_VALUE or abs(r.get("unit_price") or 0) >= MAX_VALUE for r in recs):
        raise HTTPException(422, "A quantity or price in this file is too large to be real.")
    if kind == "po_lines":
        # a purchase order uploaded again replaces its lines, so ordered quantities are never doubled
        db.execute(delete(PurchaseOrderLine).where(PurchaseOrderLine.po_key.in_({r["po_key"] for r in recs})))
        for r in recs:
            db.add(PurchaseOrderLine(po_key=r["po_key"], po_number=r["po_number"][:100], supplier_name=r["supplier_name"],
                                     description=r["description"], quantity=r["quantity"], unit_price=r["unit_price"],
                                     currency=r["currency"], source=r["source"]))
    else:
        by_grn: dict = {}
        for r in recs:
            by_grn.setdefault((r["grn_number"][:100], r["po_key"]), []).append(r)
        for (number, key), lines in by_grn.items():
            g = db.scalar(select(GoodsReceipt).where(GoodsReceipt.grn_number == number, GoodsReceipt.po_key == key))
            if g is not None:
                continue  # the same receipt uploaded again adds nothing
            g = GoodsReceipt(grn_number=number, po_key=key, po_number=lines[0]["po_number"][:100], supplier_name=lines[0]["supplier_name"],
                             received_on=lines[0]["received_on"], source=lines[0]["source"])
            g.lines = [GoodsReceiptLine(description=ln["description"], quantity=ln["quantity"]) for ln in lines]
            db.add(g)
    db.flush()
    checked = recheck(db, {r["po_key"] for r in recs})
    db.commit()
    return {"kind": kind, "rows": len(recs), "invoices_checked_again": checked}


class LineIn(BaseModel):
    description: str = Field(min_length=1, max_length=500)
    quantity: Decimal = Field(gt=0, lt=MAX_VALUE, decimal_places=4)


class ReceiptIn(BaseModel):
    grn_number: str = Field(min_length=1, max_length=100)
    po_number: str = Field(min_length=1, max_length=100)
    supplier_name: str | None = Field(None, max_length=255)
    received_on: date | None = None
    lines: list[LineIn] = Field(min_length=1)


@router.post("/goods-receipts", status_code=201)
def enter_receipt(body: ReceiptIn, db: Session = Depends(get_db), actor: Actor = Depends(get_actor)):
    key = norm_po(body.po_number)
    if not key:
        raise HTTPException(422, "The purchase order number needs letters or digits.")
    if db.scalar(select(GoodsReceipt).where(GoodsReceipt.grn_number == body.grn_number.strip(), GoodsReceipt.po_key == key)):
        raise HTTPException(409, "This goods received note is already recorded for that purchase order.")
    g = GoodsReceipt(grn_number=body.grn_number.strip(), po_key=key, po_number=body.po_number.strip(), supplier_name=body.supplier_name,
                     received_on=body.received_on, source=f"entered by {actor.name}"[:160])
    g.lines = [GoodsReceiptLine(description=ln.description.strip(), quantity=ln.quantity) for ln in body.lines]
    db.add(g)
    db.flush()
    checked = recheck(db, {key})
    db.commit()
    return {"id": g.id, "invoices_checked_again": checked}


@router.get("/goods-receipts")
def list_receipts(db: Session = Depends(get_db)):
    rows = db.scalars(select(GoodsReceipt).order_by(GoodsReceipt.received_on.desc().nullslast(), GoodsReceipt.id.desc()).limit(200))
    return [{"id": g.id, "grn_number": g.grn_number, "po_number": g.po_number, "supplier_name": g.supplier_name,
             "received_on": str(g.received_on) if g.received_on else None, "source": g.source,
             "lines": [{"description": ln.description, "quantity": f"{ln.quantity.normalize():f}"} for ln in g.lines]} for g in rows]


def _plain(v):
    return None if v is None else (f"{v.normalize():f}" if isinstance(v, Decimal) else v)


@router.get("/invoices/{invoice_id}/three-way")
def three_way_view(invoice_id: uuid.UUID, db: Session = Depends(get_db)):
    """The invoice, its PO lines and the goods received, line by line."""
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(404, "Invoice not found.")
    v = three_way.view(db, inv)
    if v is None:
        return {"available": False}
    rows = [{k: ({kk: _plain(vv) for kk, vv in r[k].items()} if isinstance(r[k], dict) else _plain(r[k])) for k in r} for r in v["rows"]]
    return {"available": True, "po_number": v["po_number"], "po_lines": v["po_lines"],
            "receipts": [{**g, "received_on": str(g["received_on"]) if g["received_on"] else None} for g in v["receipts"]], "rows": rows}
