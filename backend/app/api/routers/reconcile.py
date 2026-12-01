import tempfile
import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import uploads_on
from app.api.serialize import inv_detail
from app.core.config import get_settings
from app.db.models import Document, Invoice, ReconciliationItem, ReconciliationRun
from app.db.session import get_db
from app.pipeline.ingest import IngestError
from app.pipeline.reconcile.engine import compare_copies, match_ledger

router = APIRouter(tags=["reconciliation"])


class RunIn(BaseModel):
    kind: str  # ledger | duplicate_copy
    ledger_document_id: uuid.UUID | None = None
    invoice_document_ids: list[uuid.UUID] | None = None  # empty: every non-sheet invoice
    left_invoice_id: uuid.UUID | None = None
    right_invoice_id: uuid.UUID | None = None


def _rec(i: Invoice) -> dict:
    ref = {"invoice_id": str(i.id), "document_id": str(i.document_id), "page": i.page_start,
           "sheet": i.sheet_name, "row": i.row_index, "invoice_number": i.invoice_number}
    return {"invoice_number": i.invoice_number, "invoice_number_norm": i.invoice_number_norm, "supplier_name": i.supplier_name,
            "supplier_norm": i.supplier_norm, "customer_name": i.customer_name, "invoice_date": i.invoice_date,
            "currency": i.currency, "subtotal": i.subtotal, "tax": i.tax, "total": i.total, "ref": ref}


@router.post("/reconciliations", status_code=201)
def run(body: RunIn, db: Session = Depends(get_db)):
    if body.kind == "ledger":
        ledger_doc = db.get(Document, body.ledger_document_id) if body.ledger_document_id else None
        if not ledger_doc or ledger_doc.kind != "sheet":
            raise HTTPException(422, "ledger_document_id must be an uploaded spreadsheet.")
        ledger = [_rec(i) for i in db.scalars(select(Invoice).where(Invoice.document_id == ledger_doc.id))]
        # invoices read from PDFs and scans; a register usually lists the same invoices again
        q = select(Invoice).join(Document).where(Document.kind != "sheet")
        if body.invoice_document_ids:
            q = q.where(Invoice.document_id.in_(body.invoice_document_ids))
        invoices = [_rec(i) for i in db.scalars(q)]
        items = match_ledger(invoices, ledger)
        left, right = None, ledger_doc.id
    elif body.kind == "duplicate_copy":
        if not body.left_invoice_id or not body.right_invoice_id:
            raise HTTPException(422, "Both invoice ids are required.")
        a, b = db.get(Invoice, body.left_invoice_id), db.get(Invoice, body.right_invoice_id)
        if not a or not b:
            raise HTTPException(422, "Both invoice ids are required.")
        li = lambda inv: [{"description": x.description, "amount": x.amount} for x in inv.line_items]  # noqa: E731
        items = compare_copies(_rec(a), _rec(b), li(a), li(b))
        left, right = a.document_id, b.document_id
    else:
        raise HTTPException(422, "kind must be ledger or duplicate_copy")
    summary: dict[str, int] = {}
    for it in items:
        summary[it["category"]] = summary.get(it["category"], 0) + 1
    r = ReconciliationRun(kind=body.kind, left_document_id=left, right_document_id=right, summary=summary)
    db.add(r)
    db.flush()
    db.add_all(ReconciliationItem(run_id=r.id, **it) for it in items)
    db.commit()
    return get(r.id, db)


@router.get("/reconciliations")
def list_runs(db: Session = Depends(get_db)):
    rows = db.scalars(select(ReconciliationRun).order_by(ReconciliationRun.created_at.desc()).limit(50)).all()
    return [{"id": str(r.id), "kind": r.kind, "summary": r.summary, "created_at": r.created_at.isoformat()} for r in rows]


@router.get("/reconciliations/{run_id}")
def get(run_id: uuid.UUID, db: Session = Depends(get_db)):
    r = db.get(ReconciliationRun, run_id)
    if not r:
        raise HTTPException(404, "Run not found.")
    return {"id": str(r.id), "kind": r.kind, "summary": r.summary, "created_at": r.created_at.isoformat(),
            "items": [{"category": i.category, "severity": i.severity, "field": i.field, "left_value": i.left_value,
                       "right_value": i.right_value, "delta": i.delta, "left_ref": i.left_ref, "right_ref": i.right_ref}
                      for i in r.items]}


@router.get("/compare")
def compare(left: uuid.UUID, right: uuid.UUID, db: Session = Depends(get_db)):
    """Two invoices side by side, for a suspected duplicate. Nothing is stored."""
    a, b = db.get(Invoice, left), db.get(Invoice, right)
    if not a or not b:
        raise HTTPException(404, "Invoice not found.")
    li = lambda inv: [{"description": x.description, "amount": x.amount} for x in inv.line_items]  # noqa: E731
    items = compare_copies(_rec(a), _rec(b), li(a), li(b))
    return {"left": inv_detail(a, []), "right": inv_detail(b, []),
            "items": [{k: (str(v) if k in ("left_value", "right_value", "delta") and v is not None else v)
                       for k, v in it.items() if k not in ("left_ref", "right_ref")} for it in items]}


# ---------- a supplier's statement of account (reuses the statement parser and the ledger rules) ----------

def _statement_rows(filename: str, data: bytes) -> list[list]:
    from app.pipeline import pdf as pdf_mod
    from app.pipeline import sheets
    from app.pipeline.reconcile import supplier as sup
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise HTTPException(422, f"The statement is larger than {s.max_upload_mb} MB.")
    name = filename.lower()
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / ("statement" + Path(name).suffix)
        p.write_bytes(data)
        if name.endswith(".csv"):
            return sheets.read_csv(data, s.max_sheet_rows)[0].rows
        if name.endswith(".xlsx"):
            return sheets.read_xlsx(p, s.max_sheet_rows)[0].rows
        if name.endswith(".pdf"):
            doc = pdf_mod.open_pdf(p)
            pages = []
            for page in doc:
                source, _, raw = pdf_mod.classify_page(page)
                if source != "text_layer":
                    raise HTTPException(422, "This statement is a scan. Upload the supplier's PDF as sent, or a sheet; scanned statements are not read yet.")
                pages.append(pdf_mod.text_words(page, raw))
            return sup.rows_from_pdf_words(pages)
    raise HTTPException(422, "Upload a CSV, an XLSX or a digital PDF statement.")


@router.post("/suppliers/{key}/statement", status_code=201, dependencies=[Depends(uploads_on)])
def supplier_statement(key: str, file: UploadFile = File(...), db: Session = Depends(get_db)):
    """Matches a supplier's statement of account against our invoices, credit
    notes and confirmed payments for that supplier, and lists what is missing on
    either side."""
    from app.db.models import PaymentItem
    from app.pipeline.reconcile import statements
    from app.pipeline.reconcile import supplier as sup
    try:
        rows = _statement_rows(file.filename or "statement", file.file.read(get_settings().max_upload_mb * 1024 * 1024 + 1))
    except IngestError as e:
        raise HTTPException(422, e.message)
    invs = db.scalars(select(Invoice).join(Document).where(Invoice.supplier_norm == key,
                                                           Document.role.is_(None) | (Document.role == "invoices"))).all()
    if not invs:
        raise HTTPException(404, "No invoices on file from this supplier.")
    currency = next((i.currency for i in invs if i.currency), None)
    try:
        parsed = statements.parse_table(rows, sup.mapping_for(rows), True, currency)
    except statements.StatementError as e:
        raise HTTPException(422, str(e))
    credit_ids = {i.id for i in invs if i.doc_type == "credit_note" or (i.total is not None and i.total < 0)}
    ours = [_rec(i) for i in invs if i.id not in credit_ids and i.total is not None]
    credits = [{**_rec(i), "total": abs(i.total)} for i in invs if i.id in credit_ids and i.total is not None]
    by_id = {i.id: i for i in invs}
    payments = [{"ref": {"payment_id": str(p.id), "invoice_id": str(p.invoice_id)}, "total": p.amount, "end_to_end_id": p.end_to_end_id,
                 "invoice_number": by_id[p.invoice_id].invoice_number, "invoice_number_norm": by_id[p.invoice_id].invoice_number_norm}
                for p in db.scalars(select(PaymentItem).where(PaymentItem.invoice_id.in_(list(by_id)), PaymentItem.status == "confirmed"))]
    items = sup.reconcile(parsed, ours, payments, credits, key, currency)
    summary: dict[str, int] = {}
    for it in items:
        summary[it["category"]] = summary.get(it["category"], 0) + 1
    r = ReconciliationRun(kind="supplier_statement", summary={**summary, "supplier": key, "lines": len(parsed.lines)})
    db.add(r)
    db.flush()
    db.add_all(ReconciliationItem(run_id=r.id, **it) for it in items)
    db.commit()
    return get(r.id, db)
