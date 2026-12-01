"""Bank statement lines against our payments, decided by plain rules.
No model takes part: a payment is confirmed only by these rules or by a person.

For each money-out line, in this order:
  Tier 1  its EndToEndId, in its own column or inside the text, is one of our payments, and amount, currency,
          beneficiary account and date all agree: confirm.
  Tier 2  no usable EndToEndId, but the line names exactly one open payment's
          invoice number, with the same amount and currency and the same
          beneficiary account or a strong name match: confirm.
  Bulk    one debit equal to a whole run's total: confirm the run only when
          that run is the only thing the line could be; otherwise suggest.
  Tier 3  same amount and currency, inside the date window, a fuzzy name:
          a suggestion for a person, never a confirmation.
Never confirmed, always an exception: a different amount (bank fees
included), a different currency, another beneficiary account, two possible
payments, a second debit for a payment already paid, a line dated before
its bank file was made, and a debit with no payment at all.
A money-in line that carries one of our references is the payment coming
back: a confirmed payment becomes returned, a sent one failed."""
import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import Decimal

from rapidfuzz import fuzz

from app.pipeline.extract.normalize import norm_invoice_number, norm_supplier

OPEN = ("file_created", "sent", "exception")
TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9/\-_.]{1,34}")


@dataclass
class BankLine:
    id: object
    booking_date: date | None
    amount: Decimal  # negative = money out
    currency: str
    end_to_end_id: str | None = None
    bank_reference: str | None = None
    counterparty_name: str | None = None
    counterparty_account: str | None = None
    description: str | None = None


@dataclass
class Pay:
    id: object
    run_id: object
    end_to_end_id: str
    amount: Decimal
    currency: str
    status: str
    creditor_name: str | None = None
    creditor_account: str | None = None
    invoice_number: str | None = None
    file_made_on: date | None = None
    sent_on: date | None = None


@dataclass
class Decision:
    line_id: object
    action: str  # confirm | suggest | exception | return | fail | unmatched | ignore
    item_ids: list = field(default_factory=list)
    tier: str | None = None
    problem: str | None = None  # the exception's name
    reason: str = ""
    evidence: dict = field(default_factory=dict)


@dataclass
class Rules:
    date_window_days: int = 5
    strong_name: int = 90
    weak_name: int = 80


def name_score(a: str | None, b: str | None) -> int:
    """0 to 100: supplier names after the same normalising the duplicate checks use."""
    na, nb = norm_supplier(a), norm_supplier(b)
    if not na or not nb:
        return 0
    return int(fuzz.token_sort_ratio(na, nb))


def money(v: Decimal) -> Decimal:
    return Decimal(v).quantize(Decimal("0.01"))


def _numbers_in(line: BankLine) -> set[str]:
    text = " ".join(x for x in (line.description, line.bank_reference, line.end_to_end_id) if x)
    return {n for n in (norm_invoice_number(t) for t in TOKEN.findall(text)) if n}


def _problems(line: BankLine, p: Pay, claimed: set) -> list[str]:
    out = []
    if p.status == "confirmed" or p.id in claimed:
        out.append("duplicate_debit")
    elif p.status not in OPEN:
        out.append("payment_not_open")
    if line.currency != p.currency:
        out.append("wrong_currency")
    if money(-line.amount) != money(p.amount):
        out.append("amount_mismatch")
    if line.counterparty_account and p.creditor_account and line.counterparty_account != p.creditor_account.replace(" ", "").upper():
        out.append("wrong_beneficiary")
    if line.booking_date and p.file_made_on and line.booking_date < p.file_made_on:
        out.append("dated_before_file")
    return out


def _evidence(line: BankLine, p: Pay) -> dict:
    return {"line_amount": str(money(-line.amount)), "payment_amount": str(money(p.amount)),
            "difference": str(money(-line.amount) - money(p.amount)), "line_currency": line.currency,
            "payment_currency": p.currency, "line_account": line.counterparty_account,
            "payment_account": p.creditor_account, "line_name": line.counterparty_name, "payment_name": p.creditor_name,
            "end_to_end_id": p.end_to_end_id, "invoice_number": p.invoice_number}


def _debit(line: BankLine, pays: list[Pay], by_ref: dict, runs: dict, claimed: set, rules: Rules) -> Decision:
    # Tier 1: our own reference came back
    p = by_ref.get(line.end_to_end_id or "")
    if p is None:
        # many banks print the reference only inside the text or their own reference column; it is unique, so one hit is enough
        text = " ".join(x for x in (line.bank_reference, line.description) if x)
        hits = {t for t in TOKEN.findall(text) if t in by_ref}
        p = by_ref[hits.pop()] if len(hits) == 1 else None
    if p is not None:
        probs = _problems(line, p, claimed)
        if probs:
            return Decision(line.id, "exception", [p.id], "1", probs[0], f"EndToEndId {p.end_to_end_id} matches, but: {', '.join(probs)}.",
                            {**_evidence(line, p), "problems": probs})
        return Decision(line.id, "confirm", [p.id], "1", None, f"EndToEndId {p.end_to_end_id}, amount and currency match.", _evidence(line, p))

    open_pays = [q for q in pays if q.status in OPEN and q.id not in claimed]
    # Tier 2: the line names an invoice number
    numbers = _numbers_in(line)
    named = [q for q in pays if q.invoice_number and norm_invoice_number(q.invoice_number) in numbers and q.currency == line.currency]
    if named:
        fits = [q for q in named if q.status in OPEN and q.id not in claimed and money(q.amount) == money(-line.amount)
                and ((line.counterparty_account and q.creditor_account and line.counterparty_account == q.creditor_account.replace(" ", "").upper())
                     or name_score(line.counterparty_name, q.creditor_name) >= rules.strong_name)]
        if len(fits) == 1:
            q = fits[0]
            probs = _problems(line, q, claimed)
            if probs:
                return Decision(line.id, "exception", [q.id], "2", probs[0], f"Invoice {q.invoice_number} is named, but: {', '.join(probs)}.",
                                {**_evidence(line, q), "problems": probs})
            return Decision(line.id, "confirm", [q.id], "2", None,
                            f"Invoice {q.invoice_number}, amount, currency and beneficiary match; no other payment fits.", _evidence(line, q))
        if len(fits) > 1:
            return Decision(line.id, "exception", [q.id for q in fits], "2", "two_matches",
                            f"{len(fits)} payments fit invoice number and amount.", {"candidates": [str(q.id) for q in fits]})
        if len(named) == 1:
            q = named[0]
            probs = _problems(line, q, claimed) or ["wrong_beneficiary"]
            return Decision(line.id, "exception", [q.id], "2", probs[0], f"Invoice {q.invoice_number} is named, but: {', '.join(probs)}.",
                            {**_evidence(line, q), "problems": probs})

    # Tier 3 candidates, needed by the bulk rule too: same money, in the window, a fuzzy name
    def in_window(q: Pay) -> bool:
        start = q.sent_on or q.file_made_on
        return line.booking_date is None or start is None or start <= line.booking_date <= start + timedelta(days=rules.date_window_days)

    singles = [q for q in open_pays if q.currency == line.currency and money(q.amount) == money(-line.amount) and in_window(q)
               and name_score(line.counterparty_name, q.creditor_name) >= rules.weak_name]

    # Bulk: one debit for a whole run
    whole_runs = [rid for rid, items in runs.items()
                  if items and all(i.status in OPEN and i.id not in claimed for i in items)
                  and {i.currency for i in items} == {line.currency}
                  and not any(line.booking_date and i.file_made_on and line.booking_date < i.file_made_on for i in items)
                  and money(sum((i.amount for i in items), Decimal("0"))) == money(-line.amount) and len(items) > 1]
    if whole_runs:
        if len(whole_runs) == 1 and not singles:
            items = runs[whole_runs[0]]
            return Decision(line.id, "confirm", [i.id for i in items], "bulk", None,
                            f"One debit equals the whole run of {len(items)} payments, and nothing else fits.",
                            {"run_id": str(whole_runs[0]), "payments": len(items), "line_amount": str(money(-line.amount))})
        return Decision(line.id, "suggest", [i.id for rid in whole_runs for i in runs[rid]], "bulk", None,
                        "The debit equals a whole run, but more than one thing could fit.", {"runs": [str(r) for r in whole_runs]})

    if len(singles) == 1:
        q = singles[0]
        return Decision(line.id, "suggest", [q.id], "3", None, "Same amount and currency inside the date window, and a similar name.", _evidence(line, q))
    if len(singles) > 1:
        return Decision(line.id, "exception", [q.id for q in singles], "3", "two_matches",
                        f"{len(singles)} payments have this amount and a similar name.", {"candidates": [str(q.id) for q in singles]})
    return Decision(line.id, "unmatched", [], None, "no_payment_record", "Money left the account and no payment on file fits.",
                    {"line_amount": str(money(-line.amount)), "line_name": line.counterparty_name})


def _credit(line: BankLine, by_ref: dict) -> Decision:
    """Money in. Only our own reference makes it ours: the payment came back."""
    refs = {line.end_to_end_id} | set(TOKEN.findall(" ".join(x for x in (line.description, line.bank_reference) if x)))
    hits = [by_ref[r] for r in refs if r in by_ref]
    if not hits:
        return Decision(line.id, "ignore", [], None, None, "Money in that is not one of our payments coming back.")
    p = hits[0]
    ev = _evidence(BankLine(line.id, line.booking_date, -line.amount, line.currency, line.end_to_end_id), p)
    if money(line.amount) != money(p.amount) or line.currency != p.currency:
        return Decision(line.id, "exception", [p.id], "1", "partial_return", "A payment came back with a different amount or currency.", ev)
    if p.status == "confirmed":
        return Decision(line.id, "return", [p.id], "1", None, f"The bank returned payment {p.end_to_end_id}.", ev)
    if p.status in ("sent", "exception"):
        return Decision(line.id, "fail", [p.id], "1", None, f"Payment {p.end_to_end_id} bounced before it was confirmed.", ev)
    return Decision(line.id, "exception", [p.id], "1", "payment_not_open", f"Money came back for payment {p.end_to_end_id}, which is {p.status}.", ev)


def match(lines: list[BankLine], pays: list[Pay], rules: Rules | None = None, hold=None) -> list[Decision]:
    """One decision per line, in line order. A payment confirmed by an earlier
    line is not used again; a second line for it is a duplicate debit.
    hold(line, decision) may give a reason why a confirmation has to wait for a person."""
    rules = rules or Rules()
    by_ref = {p.end_to_end_id: p for p in pays}
    runs: dict = {}
    for p in pays:
        if p.run_id is not None:
            runs.setdefault(p.run_id, []).append(p)
    claimed: set = set()
    out = []
    for line in lines:
        d = _debit(line, pays, by_ref, runs, claimed, rules) if line.amount < 0 else _credit(line, by_ref)
        # the next lines of the same statement must see what this line did: a payment
        # confirmed here can come back further down, and it can come back only once
        after = {"confirm": "confirmed", "return": "returned", "fail": "failed"}.get(d.action)
        if d.action == "confirm" and hold is not None:
            why = hold(line, d)
            if why:
                d.action, d.reason, after = "suggest", f"{d.reason} {why}", None
        if d.action == "confirm":
            claimed.update(d.item_ids)
        for p in pays:
            if after and p.id in d.item_ids:
                p.status = after
        out.append(d)
    return out


def stale(pays: list[Pay], today: date, days: int) -> list[Pay]:
    """Payments sent to the bank more than `days` ago that no statement has confirmed."""
    return [p for p in pays if p.status == "sent" and p.sent_on and (today - p.sent_on).days > days]
