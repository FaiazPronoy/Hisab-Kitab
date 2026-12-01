"""The supplier directory: one file per supplier with its invoices, the bank
details it has used and whether they were approved, its usual amounts, and
what supplier memory has learned about its layout.

A supplier is keyed by supplier_norm, the same key the duplicate, history and
memory checks use, so this page shows exactly what those checks see."""
import uuid
from collections import defaultdict
from statistics import median

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Actor, approver
from app.api.serialize import inv_summary
from app.core.config import get_settings
from app.db.models import Correction, Document, Invoice, PaymentItem, SupplierAlias, SupplierLabel, SupplierWithholding, ValidationResult
from app.db.session import get_db
from app.pipeline import withholding
from app.pipeline.extract.bank import iban_ok
from app.pipeline.validate.risk import TRUSTED

router = APIRouter(tags=["suppliers"])


def _invoices(db, key: str | None = None):
    q = (select(Invoice).join(Document).where(Invoice.supplier_norm.is_not(None),
                                              (Document.role.is_(None) | (Document.role == "invoices")))
         .order_by(Invoice.invoice_date.desc().nullslast(), Invoice.created_at.desc()))
    if key is not None:
        q = q.where(Invoice.supplier_norm == key)
    return db.scalars(q).all()


def _money(v) -> str:
    return f"{v:.2f}"


def _name(invs) -> str:
    # the most recent printed name, so a corrected spelling wins
    return next((i.supplier_name for i in invs if i.supplier_name), invs[0].supplier_norm)


@router.get("/suppliers")
def list_suppliers(q: str | None = None, db: Session = Depends(get_db)):
    groups: dict[str, list] = defaultdict(list)
    rows = db.execute(select(Invoice.supplier_norm, Invoice.supplier_name, Invoice.status, Invoice.paid_at, Invoice.total, Invoice.currency,
                             Invoice.invoice_date, Invoice.bank_account).join(Document, Document.id == Invoice.document_id)
                      .where(Invoice.supplier_norm.is_not(None), Document.role.is_(None) | (Document.role == "invoices"))
                      .order_by(Invoice.invoice_date.desc().nullslast(), Invoice.created_at.desc()))
    for inv in rows:
        groups[inv.supplier_norm].append(inv)
    changed = {r for r in db.scalars(select(Invoice.supplier_norm).join(ValidationResult).where(
        ValidationResult.rule_code == "BANK_CHANGED", Invoice.status != "approved"))}
    out = []
    for key, invs in groups.items():
        name = _name(invs)
        if q and q.lower() not in name.lower() and q.lower() not in key:
            continue
        totals: dict[str, object] = defaultdict(lambda: 0)
        for i in invs:
            if i.total is not None and i.currency:
                totals[i.currency] += i.total
        out.append({
            "key": key, "name": name, "invoices": len(invs),
            "to_review": sum(i.status == "needs_review" for i in invs),
            "unpaid": sum(i.status in ("approved", "auto_validated") and i.paid_at is None for i in invs),
            "totals": {c: _money(v) for c, v in sorted(totals.items())},
            "last_invoice_date": next((str(i.invoice_date) for i in invs if i.invoice_date), None),
            "bank_accounts": len({i.bank_account for i in invs if i.bank_account}),
            "bank_changed": key in changed,
        })
    out.sort(key=lambda s: (not s["bank_changed"], -s["to_review"], s["name"].lower()))
    return out


@router.get("/suppliers/{key}")
def get_supplier(key: str, db: Session = Depends(get_db)):
    invs = _invoices(db, key)
    if not invs:
        raise HTTPException(404, "Supplier not found.")
    trusted = [i for i in invs if i.status in TRUSTED]

    # bank details in the order they were first seen
    banks: dict[str, dict] = {}
    for i in sorted(invs, key=lambda i: (i.invoice_date is None, i.invoice_date, i.created_at)):
        if not i.bank_account:
            continue
        b = banks.setdefault(i.bank_account, {
            "account": i.bank_account, "kind": "iban" if iban_ok(i.bank_account) else "account",
            "first_seen": None, "last_seen": None, "invoices": 0, "approved_invoices": 0, "approved_by": []})
        when = str(i.invoice_date) if i.invoice_date else i.created_at.date().isoformat()
        b["first_seen"] = b["first_seen"] or when
        b["last_seen"] = when
        b["invoices"] += 1
        if i.status in TRUSTED:
            b["approved_invoices"] += 1
            if i.approved_by and i.approved_by not in b["approved_by"]:
                b["approved_by"].append(i.approved_by)
    flagged = {i.bank_account for i in invs for f in i.findings if f.rule_code == "BANK_CHANGED"}
    for b in banks.values():
        b["status"] = "approved" if b["approved_invoices"] else "changed" if b["account"] in flagged else "unconfirmed"

    usual = []
    by_ccy: dict[str, list] = defaultdict(list)
    for i in trusted:
        if i.total is not None and i.currency:
            by_ccy[i.currency].append(abs(i.total))
    for c, vals in sorted(by_ccy.items()):
        usual.append({"currency": c, "invoices": len(vals), "median": _money(median(vals)),
                      "lowest": _money(min(vals)), "highest": _money(max(vals))})

    labels = db.scalars(select(SupplierLabel).where(SupplierLabel.supplier_norm == key)
                        .order_by(SupplierLabel.hits.desc(), SupplierLabel.field)).all()
    aliases = db.scalars(select(SupplierAlias).where(SupplierAlias.supplier_norm == key)).all()
    return {
        "key": key, "name": _name(invs),
        "currencies": sorted({i.currency for i in invs if i.currency}),
        "bank_accounts": list(banks.values()),
        "usual_amounts": usual,
        "labels": [{"field": sl.field, "label": sl.label, "hits": sl.hits} for sl in labels],
        "aliases": [a.alias_norm for a in aliases],
        "invoices": [{**inv_summary(i), "due_date": str(i.due_date) if i.due_date else None,
                      "bank_account": i.bank_account, "approved_by": i.approved_by,
                      "paid": i.paid_at is not None} for i in invs],
    }


# ---------- VAT and tax deducted at source (demo rates, config/withholding.yaml) ----------

class WithholdingIn(BaseModel):
    vds_code: str | None = None
    tds_code: str | None = None
    has_psr: bool = True


@router.get("/withholding/rates")
def withholding_rates():
    """The VDS and TDS categories the app knows, with their demo rates."""
    r = withholding.rates()
    return {k: [{"code": c, "rate": str(v["rate"]), "label": v["label"]} for c, v in r[k].items()] for k in ("vds", "tds")}


@router.get("/suppliers/{key}/withholding")
def get_withholding(key: str, db: Session = Depends(get_db)):
    w = db.get(SupplierWithholding, key)
    return {"vds_code": w.vds_code if w else None, "tds_code": w.tds_code if w else None, "has_psr": w.has_psr if w else True,
            "set_by": w.set_by if w else None}


@router.put("/suppliers/{key}/withholding")
def set_withholding(key: str, body: WithholdingIn, db: Session = Depends(get_db), actor: Actor = Depends(approver)):
    """Decides how much of a payment is held back, so only an approver sets it. Every invoice still to be paid logs the change."""
    r = withholding.rates()
    if body.vds_code and body.vds_code not in r["vds"]:
        raise HTTPException(422, "Unknown VDS category.")
    if body.tds_code and body.tds_code not in r["tds"]:
        raise HTTPException(422, "Unknown TDS category.")
    w = db.get(SupplierWithholding, key) or SupplierWithholding(supplier_norm=key)
    was = f"VDS {w.vds_code or 'none'}, TDS {w.tds_code or 'none'}, PSR {'yes' if w.has_psr is not False else 'no'}"
    now = f"VDS {body.vds_code or 'none'}, TDS {body.tds_code or 'none'}, PSR {'yes' if body.has_psr else 'no'}"
    if was != now:
        for i in _invoices(db, key):
            if i.paid_at is None and i.payment_batch_id is None:
                db.add(Correction(invoice_id=i.id, field="withholding", old_value=was, new_value=now, reason="supplier withholding set",
                                  corrected_by=actor.name, corrected_by_id=actor.user_id))
    w.vds_code, w.tds_code, w.has_psr, w.set_by = body.vds_code, body.tds_code, body.has_psr, actor.name
    db.merge(w)
    db.commit()
    return get_withholding(key, db)


@router.get("/payment-items/{item_id}/vds-certificate")
def vds_certificate(item_id: uuid.UUID, db: Session = Depends(get_db)):
    """What a VAT deduction certificate (Mushak 6.6) needs to state for one payment.
    A summary for the accountant, not the official form."""
    p = db.get(PaymentItem, item_id)
    if p is None or not p.vds:
        raise HTTPException(404, "No VAT was deducted at source on this payment.")
    inv = db.get(Invoice, p.invoice_id)
    s = get_settings()
    return {"form": "Mushak 6.6 (summary, not the official layout)", "withholding_entity": s.payer_name,
            "supplier": inv.supplier_name, "supplier_bin": inv.supplier_bin, "invoice_number": inv.invoice_number,
            "invoice_date": str(inv.invoice_date) if inv.invoice_date else None, "value_without_vat": f"{(abs(inv.total) - abs(inv.tax or 0)):.2f}",
            "vat_on_invoice": f"{abs(inv.tax or 0):.2f}", "vat_deducted": f"{p.vds:.2f}", "paid_on": p.confirmed_at.date().isoformat() if p.confirmed_at else None,
            "payment_reference": p.end_to_end_id, "rates_note": "Demo rates; check the current NBR order."}
