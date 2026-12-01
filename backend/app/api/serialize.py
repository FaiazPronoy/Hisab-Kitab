from decimal import Decimal

from sqlalchemy.orm import defer, selectinload

from app.db.models import Document, Invoice, ValidationResult

# what a list of invoices needs: the severities of the findings, and none of the evidence kept for the reading screen
SUMMARY = (selectinload(Invoice.findings).load_only(ValidationResult.severity), defer(Invoice.run_record), defer(Invoice.tax_lines),
           defer(Invoice.flags), defer(Invoice.bank_evidence), defer(Invoice.bin_evidence), defer(Invoice.related_evidence))


def doc_out(d: Document, detail: bool = False) -> dict:
    out = {"id": str(d.id), "filename": d.filename, "kind": d.kind, "role": d.role, "source": d.source or "upload", "sender": d.sender,
           "status": d.status, "size_bytes": d.size_bytes,
           "page_count": d.page_count, "pages_done": d.pages_done, "pages_failed": d.pages_failed,
           "error_code": d.error_code, "error_message": d.error_message, "created_at": d.created_at.isoformat()}
    if detail:
        out["pages"] = [{"page_no": p.page_no, "status": p.status, "source": p.source, "reason": p.reason,
                         "ocr_conf": p.ocr_conf, "duration_ms": p.duration_ms, "error": p.error} for p in sorted(d.pages, key=lambda p: p.page_no)]
        out["invoices"] = [inv_summary(i) for i in d.invoices]
    return out


def _s(v):
    return None if v is None else str(v)


def _m(v):
    # NUMERIC(18,4) in the database, two places on screen
    return None if v is None else f"{v:.2f}"


def _q(v):
    if v is None:
        return None
    s = format(v, "f") if isinstance(v, Decimal) else str(v)
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def _trim_num(v) -> str | None:
    if v is None:
        return None
    s = format(v, "f") if isinstance(v, Decimal) else str(v)
    if "." in s:
        s = s.rstrip("0").rstrip(".")
    return s


def inv_summary(i: Invoice) -> dict:
    return {"id": str(i.id), "document_id": str(i.document_id), "status": i.status, "doc_type": i.doc_type,
            "invoice_number": i.invoice_number, "invoice_date": _s(i.invoice_date), "supplier_name": i.supplier_name,
            "customer_name": i.customer_name, "currency": i.currency, "total": _m(i.total),
            "page_start": i.page_start, "page_end": i.page_end, "sheet_name": i.sheet_name, "row_index": i.row_index,
            "overall_confidence": i.overall_confidence, "paid": i.paid_at is not None,
            "payment_run_id": _s(i.payment_run_id),
            "findings": {sev: sum(f.severity == sev for f in i.findings) for sev in ("critical", "error", "warning", "info")}}


def inv_detail(i: Invoice, corrections) -> dict:
    out = inv_summary(i)
    out.update({
        "version": i.version, "flags": i.flags or [], "run_record": i.run_record, "filename": i.document.filename if i.document else None,
        "document_role": i.document.role if i.document else None,
        "bank_account": i.bank_account, "bank_evidence": i.bank_evidence,
        "supplier_bin": i.supplier_bin, "bin_evidence": i.bin_evidence, "supplier_key": i.supplier_norm,
        "related_invoice_number": i.related_invoice_number, "related_evidence": i.related_evidence,
        "applied_to_invoice_id": _s(i.applied_to_invoice_id),
        "payment_terms": i.payment_terms, "terms_due_date": _s(i.terms_due_date),
        "approved_by": i.approved_by, "approved_at": i.approved_at.isoformat() if i.approved_at else None,
        "payment_batch_id": _s(i.payment_batch_id), "boundary_confidence": i.boundary_confidence,
        "subtotal": _m(i.subtotal), "tax": _m(i.tax), "discount": _m(i.discount), "shipping": _m(i.shipping),
        "due_date": _s(i.due_date), "po_number": i.po_number, "tax_lines": i.tax_lines or [],
        "fields": {f.name: {"value_raw": f.value_raw, "value": f.value_norm, "confidence": f.confidence, "page": f.page_no,
                            "line_id": f.line_id, "bbox": f.bbox, "quote": f.evidence_quote, "source": f.source,
                            "null_reason": f.null_reason, "verified": f.verified} for f in i.fields},
        "line_items": [{"idx": li.idx, "description": li.description, "quantity": _trim_num(li.quantity), "unit_price": _trim_num(li.unit_price),
                        "amount": _m(li.amount), "confidence": li.confidence, "evidence": li.evidence} for li in i.line_items],
        "findings_list": [{"rule_code": f.rule_code, "severity": f.severity, "field": f.field, "message": f.message,
                           "expected": f.expected, "actual": f.actual,
                           "related_invoice_id": _s(f.related_invoice_id)} for f in i.findings],
        "corrections": [{"field": c.field, "old_value": c.old_value, "new_value": c.new_value, "reason": c.reason,
                         "corrected_by": c.corrected_by, "created_at": c.created_at.isoformat()} for c in corrections],
    })
    return out
