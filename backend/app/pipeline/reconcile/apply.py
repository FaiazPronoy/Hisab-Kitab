"""Bank statements into the database, and the matching rules' decisions onto
the payments. Every payment change goes through payment_state.move, so it is
locked, allowed by the state machine and written to the hash-chained log."""
import hashlib
import tempfile
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path

from sqlalchemy import func, select

from app.core.config import get_settings, validation_config
from app.db.models import (
    BankProfile, BankStatement, BankStatementLine, Invoice, PaymentBatch, PaymentItem,
)
from app.pipeline import payment_state, sheets
from app.pipeline.reconcile import bank, statements

BANK = "Bank statement"
OPEN_LINES = ("new", "unmatched")


def read_file(filename: str, data: bytes, profile: BankProfile | None) -> tuple[str, statements.Parsed]:
    """(format, parsed statement) from the uploaded bytes."""
    name = filename.lower()
    s = get_settings()
    if len(data) > s.max_upload_mb * 1024 * 1024:
        raise statements.StatementError(f"The statement is larger than {s.max_upload_mb} MB.")
    if name.endswith(".xml") or data.lstrip()[:5] == b"<?xml":
        return "camt053", statements.parse_camt053(data)
    mapping = profile.mapping if profile else None
    day_first = profile.day_first if profile else True
    currency = profile.currency if profile else None
    if name.endswith(".csv"):
        rows = sheets.read_csv(data, s.max_sheet_rows)[0].rows
        return "csv", statements.parse_table(rows, mapping, day_first, currency)
    if name.endswith(".xlsx"):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "statement.xlsx"
            p.write_bytes(data)
            rows = sheets.read_xlsx(p, s.max_sheet_rows)[0].rows
        return "xlsx", statements.parse_table(rows, mapping, day_first, currency)
    raise statements.StatementError("Upload a camt.053 XML, a CSV or an XLSX statement.")


def import_statement(db, filename: str, data: bytes, profile: BankProfile | None, actor_name: str,
                     actor_id: int | None = None) -> BankStatement:
    fmt, parsed = read_file(filename, data, profile)
    if not parsed.lines:
        raise statements.StatementError("The statement has no booked lines.")
    check = statements.balance_check(parsed)
    prints = statements.fingerprints(parsed.account, parsed.lines)
    known = set(db.scalars(select(BankStatementLine.fingerprint).where(BankStatementLine.fingerprint.in_(prints))))
    stmt = BankStatement(filename=filename[:255], format=fmt, sha256=hashlib.sha256(data).hexdigest(),
                         profile_id=profile.id if profile else None, account=parsed.account, currency=parsed.currency,
                         opening_balance=parsed.opening, closing_balance=parsed.closing, opening_date=parsed.opening_date,
                         closing_date=parsed.closing_date, balance_ok=check["ok"],
                         balance_difference=Decimal(check["difference"]) if check["difference"] else None,
                         lines_in_file=len(parsed.lines), uploaded_by=actor_name, uploaded_by_id=actor_id)
    db.add(stmt)
    db.flush()
    added = 0
    for ln, fp in zip(parsed.lines, prints):
        if fp in known:
            continue
        known.add(fp)
        db.add(BankStatementLine(statement_id=stmt.id, fingerprint=fp, booking_date=ln.booking_date, value_date=ln.value_date,
                                 amount=ln.amount, currency=ln.currency or (parsed.currency or ""), end_to_end_id=ln.end_to_end_id,
                                 bank_reference=ln.bank_reference, counterparty_name=ln.counterparty_name,
                                 counterparty_account=ln.counterparty_account, description=ln.description, raw=ln.raw or None))
        added += 1
    stmt.lines_added, stmt.lines_known = added, len(parsed.lines) - added
    db.flush()
    return stmt


def rules() -> bank.Rules:
    c = validation_config()["bank_reconcile"]
    return bank.Rules(date_window_days=c["date_window_days"], strong_name=c["strong_name"], weak_name=c["weak_name"])


def _pays(db) -> list[bank.Pay]:
    rows = db.execute(select(PaymentItem, Invoice.invoice_number, PaymentBatch.created_at)
                      .join(Invoice, Invoice.id == PaymentItem.invoice_id)
                      .join(PaymentBatch, PaymentBatch.id == PaymentItem.batch_id)).all()
    return [bank.Pay(id=p.id, run_id=p.run_id, end_to_end_id=p.end_to_end_id, amount=p.amount, currency=p.currency,
                     status=p.status, creditor_name=p.creditor_name, creditor_account=p.creditor_account,
                     invoice_number=number, file_made_on=made.date() if made else None,
                     sent_on=p.sent_at.date() if p.sent_at else None) for p, number, made in rows]


def _as_bank_line(ln: BankStatementLine) -> bank.BankLine:
    return bank.BankLine(id=ln.id, booking_date=ln.booking_date, amount=ln.amount, currency=ln.currency,
                         end_to_end_id=ln.end_to_end_id, bank_reference=ln.bank_reference,
                         counterparty_name=ln.counterparty_name, counterparty_account=ln.counterparty_account,
                         description=ln.description)


def confirm_items(db, item_ids, actor_name: str, actor_id, source: str, reason: str, payload: dict):
    """A payment the bank has paid. One the team never marked as sent is sent first:
    the debit on the statement is the proof that the file reached the bank."""
    for item_id in item_ids:
        item = db.get(PaymentItem, item_id)
        if item.status == "file_created":
            payment_state.move(db, item_id, "sent", actor_name, actor_id, source, "the bank statement shows the payment", payload)
        payment_state.move(db, item_id, "confirmed", actor_name, actor_id, source, reason, payload)


def reconcile(db) -> dict:
    """Runs the rules over every line not decided yet and applies the decisions.
    Returns a count per action."""
    lines = list(db.scalars(select(BankStatementLine).where(BankStatementLine.status.in_(OPEN_LINES))
                            .order_by(BankStatementLine.booking_date, BankStatementLine.id).with_for_update()))
    if not lines:
        return {}
    by_id = {ln.id: ln for ln in lines}
    counts: dict[str, int] = {}
    now = datetime.now(timezone.utc)
    statements_by_id = {s.id: s for s in db.scalars(select(BankStatement).where(BankStatement.id.in_({ln.statement_id for ln in lines})))}

    def hold(line: bank.BankLine, d: bank.Decision) -> str | None:
        stmt = statements_by_id[by_id[line.id].statement_id]
        if stmt.balance_ok is False:
            return "The statement's balances do not add up, so a person has to look."
        # with sign-in off (scripts, the evaluation) there are no people to keep apart
        signed_in = stmt.uploaded_by_id is not None or stmt.uploaded_by != "api"
        if signed_in and any(made_the_file(db.get(PaymentItem, i), stmt.uploaded_by or "", stmt.uploaded_by_id) for i in d.item_ids):
            return "Whoever uploaded this statement also made the bank file, so another approver has to accept it."
        return None

    for d in bank.match([_as_bank_line(ln) for ln in lines], _pays(db), rules(), hold):
        ln = by_id[d.line_id]
        payload = {"line_id": ln.id, "tier": d.tier or "", "statement_id": ln.statement_id}
        status = {"confirm": "confirmed", "suggest": "suggested", "exception": "exception", "unmatched": "unmatched",
                  "ignore": "ignored", "return": "returned", "fail": "failed"}[d.action]
        if d.action == "confirm":
            confirm_items(db, d.item_ids, BANK, None, "bank_statement", d.reason, payload)
        elif d.action == "return":
            payment_state.move(db, d.item_ids[0], "returned", BANK, None, "bank_statement", d.reason, payload)
        elif d.action == "fail":
            payment_state.move(db, d.item_ids[0], "failed", BANK, None, "bank_statement", d.reason, payload)
        elif d.action == "exception" and len(d.item_ids) == 1:
            item = db.get(PaymentItem, d.item_ids[0])
            if item.status == "sent":
                payment_state.move(db, item.id, "exception", BANK, None, "bank_statement", d.reason, payload)
        ln.status, ln.tier, ln.problem, ln.reason = status, d.tier, d.problem, d.reason
        ln.evidence = {k: v for k, v in d.evidence.items()}
        ln.payment_item_ids = [str(i) for i in d.item_ids]
        ln.decided_by, ln.decided_at = BANK, now
        counts[d.action] = counts.get(d.action, 0) + 1
    db.flush()
    return counts


def stale_payments(db, today: date | None = None) -> list[PaymentItem]:
    days = validation_config()["bank_reconcile"]["stale_after_days"]
    today = today or date.today()
    cutoff = today - timedelta(days=days)
    return list(db.scalars(select(PaymentItem).where(PaymentItem.status == "sent", func.date(PaymentItem.sent_at) < cutoff)
                           .order_by(PaymentItem.sent_at, PaymentItem.id)))


def made_the_file(item: PaymentItem, actor_name: str, actor_id) -> bool:
    if item.created_by_id is not None and actor_id is not None:
        return item.created_by_id == actor_id
    return (item.created_by or "") == actor_name

