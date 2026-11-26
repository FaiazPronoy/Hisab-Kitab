"""Every check is deterministic Python on Decimal values. Each finding is
{rule_code, severity, field, message, expected, actual}."""
from datetime import date, timedelta
from decimal import Decimal

from app.core.config import validation_config

ZERO = Decimal("0")


def _show(v):
    if v is None:
        return None
    return f"{v:.2f}" if isinstance(v, Decimal) and v == v.quantize(Decimal("0.01")) else str(v)


def F(code, severity, field, message, expected=None, actual=None):
    return {"rule_code": code, "severity": severity, "field": field, "message": message,
            "expected": _show(expected), "actual": _show(actual)}


def tol(value: Decimal, abs_: float, pct: float) -> Decimal:
    return max(Decimal(str(abs_)), abs(value) * Decimal(str(pct)))


def check(inv: dict, meta: dict, items: list[dict], tax_lines: list[dict], flags: list[str], today: date | None = None) -> list[dict]:
    """inv: typed values. meta: per-field {confidence, null_reason, verified, source}."""
    cfg = validation_config()
    t = cfg["tolerance"]
    today = today or date.today()
    out = []
    credit = inv.get("doc_type") == "credit_note"

    for f in cfg["key_fields"]:
        if inv.get(f) in (None, ""):
            reason = (meta.get(f) or {}).get("null_reason")
            if reason == "unverified":
                continue  # reported once as GROUNDING_FAILED below
            out.append(F("REQ_MISSING", "error", f, f"{f.replace('_', ' ')} is missing ({reason or 'not found'})."))
    for f in cfg["optional_fields"]:
        if inv.get(f) in (None, "") and (meta.get(f) or {}).get("null_reason") != "not_in_sheet":
            out.append(F("OPT_MISSING", "warning", f, f"{f.replace('_', ' ')} is not on the document."))

    for f, m in meta.items():
        if (m or {}).get("null_reason") == "unverified":
            out.append(F("GROUNDING_FAILED", "critical", f, "The extracted value could not be found in the document text, so it was removed.",
                         actual=m.get("rejected_value")))

    for i, it in enumerate(items):
        ev = it.get("evidence") or {}
        for cell in ev.get("rejected") or []:
            out.append(F("GROUNDING_FAILED", "critical", f"line_items[{i}].{cell}",
                         f"Line {i + 1}: The extracted {cell} could not be found in the cited line, so it was removed."))

    for i, it in enumerate(items):
        q, p, a = (_d(it.get(k)) for k in ("quantity", "unit_price", "amount"))
        if q is None and p is not None and a is not None and abs(a - p) > tol(a, t["line_math_abs"], t["line_math_pct"]):
            # a price and an amount that differ mean a quantity was printed; it must not vanish silently
            out.append(F("LINE_QTY_MISSING", "warning", f"line_items[{i}].quantity",
                         f"Line {i + 1}: no quantity was read, but the amount is not the unit price.", actual=a))
            continue
        if q is None or p is None or a is None:
            continue
        exp = (q * p).quantize(Decimal("0.01"))
        diff = abs(exp - a)
        if diff > tol(a, t["line_math_abs"], t["line_math_pct"]):
            sev = "error" if a and diff / abs(a) > Decimal(str(t["line_math_error_pct"])) else "warning"
            out.append(F("LINE_MATH", sev, f"line_items[{i}].amount", f"Line {i + 1}: quantity x unit price does not match the amount.", exp, a))

    sub, tax, total = (_d(inv.get(k)) for k in ("subtotal", "tax", "total"))
    # discounts are often printed with a minus sign; it is always taken off
    disc, ship = abs(_d(inv.get("discount")) or ZERO), _d(inv.get("shipping")) or ZERO
    if credit:
        disc = -disc  # on a credit note the discount shrinks a negative amount
    amounts = [_d(it.get("amount")) for it in items]
    if sub is not None and amounts and all(a is not None for a in amounts):
        s = sum(amounts, ZERO)
        if credit and s > 0 > sub:
            s = -s  # credit notes list positive lines under a negative subtotal
        if abs(s - sub) > max(Decimal(str(t["subtotal_abs"])), Decimal(str(t["subtotal_per_line"])) * len(amounts)):
            out.append(F("SUBTOTAL_SUM", "error", "subtotal", "Line items do not add up to the subtotal.", s, sub))

    tax_sum = sum((_d(x.get("amount")) or ZERO for x in tax_lines), ZERO) if tax_lines else None
    if tax is not None and tax_sum is not None and abs(tax_sum - tax) > tol(tax, t["tax_lines_abs"], t["tax_lines_pct"]):
        out.append(F("TAX_LINES", "warning", "tax", "Tax lines do not add up to the tax total.", tax_sum, tax))

    sub_to_use = sub
    is_sub_derived = False
    if sub_to_use is None and items and amounts and all(a is not None for a in amounts):
        sub_to_use = sum(amounts, ZERO)
        if credit and sub_to_use > 0 and (total or ZERO) < 0:
            sub_to_use = -sub_to_use
        is_sub_derived = True

    if total is not None and sub_to_use is not None:
        tax_used = tax if tax is not None else (tax_sum or ZERO)
        exp = sub_to_use - disc + ship + tax_used
        allowed = max(Decimal(str(t["total_abs"])), Decimal(str(t["total_per_line"])) * (len(items) + len(tax_lines)))
        if abs(exp - total) > allowed:
            if abs((sub_to_use - disc + ship) - total) <= allowed and tax_used:
                out.append(F("TAX_INCLUSIVE", "info", "total", "Totals only reconcile if the prices already include tax."))
            else:
                if is_sub_derived:
                    msg = "Derived subtotal from line items, discount, shipping and tax do not add up to the total."
                else:
                    msg = ("Subtotal, discount, shipping and tax do not add up to the total." if tax is not None or tax_sum is not None
                           else "The total does not match the printed amounts and no tax is printed; a tax line may be missing.")
                out.append(F("TOTAL_MATH", "error", "total", msg, exp, total))
        if tax is not None and sub_to_use > 0:
            rate = tax / sub_to_use
            if rate < 0 or rate > Decimal(str(cfg["tax_rate"]["max_plausible"])):
                out.append(F("TAX_RATE", "warning", "tax", f"Effective tax rate {rate:.1%} looks wrong.", actual=f"{rate:.4f}"))

    out += bangladesh(inv, sub_to_use, disc, tax, flags, cfg)

    if total is not None:
        if (total <= 0 and not credit) or abs(total) > cfg["amount"]["absurd_total"]:
            out.append(F("AMOUNT_SANITY", "warning", "total", "The total is zero, negative or implausibly large.", actual=total))

    d = inv.get("invoice_date")
    if d is not None:
        if d.year < cfg["date"]["min_year"]:
            out.append(F("DATE_SANITY", "error", "invoice_date", "The invoice date is implausibly old.", actual=d))
        elif d > today + timedelta(days=cfg["date"]["future_days"]):
            out.append(F("DATE_SANITY", "warning", "invoice_date", "The invoice date is in the future.", actual=d))
        due = inv.get("due_date")
        if due is not None and due < d:
            out.append(F("DATE_SANITY", "warning", "due_date", "The due date is before the invoice date.", d, due))
    for f in ("invoice_date", "due_date"):
        if (meta.get(f) or {}).get("ambiguous_date"):
            out.append(F("DATE_SANITY", "warning", f, "Day and month could be swapped; please confirm the date."))

    if "ambiguous_currency" in flags:
        out.append(F("CURRENCY", "warning", "currency", "Only a $ sign is printed; the currency was assumed to be USD."))

    kmin = cfg["confidence"]["key_field_min"]
    for f in cfg["key_fields"]:
        c = (meta.get(f) or {}).get("confidence")
        if inv.get(f) not in (None, "") and c is not None and c < kmin and (meta.get(f) or {}).get("source") != "user":
            out.append(F("LOW_CONFIDENCE", "warning", f, f"Low confidence in {f.replace('_', ' ')} ({c:.2f}).", actual=c))
    if (meta.get("total") or {}).get("source") == "vision":
        out.append(F("LOW_CONFIDENCE", "warning", "total", "Read from the page image; no text evidence to highlight."))

    if "hidden_text" in flags:
        out.append(F("HIDDEN_TEXT", "warning", None, "The PDF holds text a reader cannot see (white or tiny). Check it by hand."))
    if "suspicious_content" in flags:
        out.append(F("SUSPICIOUS_CONTENT", "warning", None, "The document contains instruction-like text. Check it by hand."))
    if "model_unavailable" in flags:
        out.append(F("MODEL_FALLBACK", "warning", None, "The model was unavailable, so the offline rules read this invoice. Check every field."))
    if "extraction_failed" in flags:
        out.append(F("EXTRACTION_FAILED", "error", None, "The extraction model returned no usable answer."))
    if "long_segment" in flags:
        out.append(F("LONG_SEGMENT", "info", None, "Invoice spans many pages; header fields were read from the first and last pages."))
    return out


def bangladesh(inv: dict, base, disc, tax, flags: list[str], cfg: dict) -> list[dict]:
    """Taka invoices and Mushak 6.3 VAT invoices: the VAT must be charged at a
    Bangladesh rate, and a Mushak 6.3 must carry the seller's 13 digit BIN."""
    bd = cfg["bangladesh"]
    mushak = "mushak_6_3" in flags
    if inv.get("currency") != "BDT" and not mushak:
        return []
    out = []
    net = base - disc if base is not None else None
    if tax and net and net > 0:
        rate = tax / net
        rates = [Decimal(str(r)) for r in bd["vat_rates"]]
        if all(abs(rate - r) > Decimal(str(bd["vat_rate_tolerance"])) for r in rates):
            allowed = ", ".join(f"{r * 100:g}%" for r in rates)
            out.append(F("VAT_RATE_BD", "warning", "tax",
                         f"VAT is {rate:.2%} of the net amount; Bangladesh VAT is {allowed}.", actual=f"{rate:.4f}"))
    b = inv.get("supplier_bin")
    if b and (len(b) != bd["bin_digits"] or not b.isdigit()):
        out.append(F("BIN_INVALID", "warning", "supplier_bin",
                     f"The seller's BIN has {len(b)} digits; a BIN has {bd['bin_digits']}.", actual=b))
    elif mushak and not b:
        out.append(F("BIN_MISSING", "warning", "supplier_bin", "A Mushak 6.3 VAT invoice must show the seller's BIN; none was found."))
    return out


def _d(v):
    if v is None or v == "":
        return None
    return v if isinstance(v, Decimal) else Decimal(str(v))
