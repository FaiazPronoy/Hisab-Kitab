"""Bank statements in: ISO 20022 camt.053 XML, or a CSV or XLSX export read
with a column mapping saved per bank. Out: one list of lines, money in
Decimal, a debit negative and a credit positive, plus the opening and closing
balances when the statement prints them.

camt.053 paths follow the bank guides (for example mBank's camt.053.001.08
description, 2026): balances in Stmt/Bal with Tp/CdOrPrtry/Cd OPBD or CLBD,
Amt with a Ccy attribute, CdtDbtInd and Dt/Dt; entries in Stmt/Ntry with Amt,
CdtDbtInd, Sts/Cd, BookgDt/Dt, ValDt/Dt and AcctSvcrRef; and per transaction
NtryDtls/TxDtls/Refs/EndToEndId, RltdPties (Cdtr or Dbtr name and account)
and RmtInf/Ustrd. Namespaces are ignored, so other camt.053 versions read
the same way."""
import hashlib
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from xml.etree import ElementTree as ET

from app.pipeline.extract.normalize import ascii_digits, parse_amount, parse_currency, parse_date

# a bank's export, column by column: what each header means
SYNONYMS = {
    "booking_date": ["date", "booking date", "posting date", "transaction date", "trans date", "txn date", "tran date", "value date"],
    "value_date": ["value date", "val date"],
    "amount": ["amount", "signed amount", "transaction amount", "amount bdt", "amount tk"],
    "debit": ["debit", "withdrawal", "withdrawals", "debit amount", "dr", "paid out", "money out"],
    "credit": ["credit", "deposit", "deposits", "credit amount", "cr", "paid in", "money in"],
    "direction": ["dr cr", "dr/cr", "debit credit", "type", "cdtdbtind"],
    "currency": ["currency", "ccy", "cur"],
    "bank_reference": ["bank reference", "bank ref", "transaction id", "txn id", "cheque no", "instrument no"],
    "end_to_end_id": ["end to end id", "endtoendid", "e2e id", "end to end reference", "payment reference"],
    "counterparty_name": ["beneficiary", "payee", "counterparty", "beneficiary name", "name"],
    "counterparty_account": ["beneficiary account", "account no", "counterparty account", "iban", "to account"],
    "description": ["description", "narration", "particulars", "details", "remarks", "reference", "remittance"],
    "balance": ["balance", "running balance", "closing balance"],
}
OPENING = re.compile(r"\b(opening|brought forward|b/f|balance forward)\b", re.I)
CLOSING = re.compile(r"\b(closing|carried forward|c/f)\b", re.I)
NOT_PROVIDED = {"", "NOTPROVIDED", "NOT PROVIDED", "NONREF"}
MAX_XML_BYTES = 20 * 1024 * 1024


class StatementError(Exception):
    """A statement that cannot be read. The message says why."""


@dataclass
class Line:
    booking_date: date | None
    amount: Decimal  # negative = money out of our account
    currency: str
    value_date: date | None = None
    end_to_end_id: str | None = None
    bank_reference: str | None = None
    counterparty_name: str | None = None
    counterparty_account: str | None = None
    description: str | None = None
    raw: dict = field(default_factory=dict)


@dataclass
class Parsed:
    format: str
    account: str | None = None
    currency: str | None = None
    opening: Decimal | None = None
    closing: Decimal | None = None
    opening_date: date | None = None
    closing_date: date | None = None
    lines: list[Line] = field(default_factory=list)


# ---------- shared small helpers ----------

def clean_ref(v) -> str | None:
    s = re.sub(r"\s+", " ", str(v or "")).strip()
    return None if s.upper() in NOT_PROVIDED else s[:140]


def norm_account(v) -> str | None:
    s = re.sub(r"[\s\-]", "", str(v or "")).upper()
    return s or None


def signed_amount(raw, direction: str | None = None) -> Decimal | None:
    """An amount cell that may carry Dr or Cr: Dr is money out (negative), Cr money in.
    Without a marker the printed sign decides. Lakh grouping, Bangla digits, Tk, BDT and ৳ are fine."""
    if raw is None or str(raw).strip() == "":
        return None
    s = ascii_digits(str(raw)).strip()
    marker = (direction or "").strip().upper()
    m = re.search(r"\b(DR|CR|DBIT|CRDT)\b\.?$", s, re.I)
    if m:
        marker = m.group(1).upper()
        s = s[:m.start()].strip()
    # parse_amount treats a bare CR as negative (an invoice's credit note); here it is handled above
    v = parse_amount(s)
    if v is None:
        return None
    if marker in ("DR", "DBIT", "D", "DEBIT"):
        return -abs(v)
    if marker in ("CR", "CRDT", "C", "CREDIT"):
        return abs(v)
    return v


# ---------- camt.053 ----------

def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _child(el, *path):
    for name in path:
        if el is None:
            return None
        el = next((c for c in el if _local(c.tag) == name), None)
    return el


def _text(el, *path) -> str | None:
    c = _child(el, *path)
    return c.text.strip() if c is not None and c.text and c.text.strip() else None


def safe_xml(data: bytes):
    """Parses statement XML with no DTD at all: a DOCTYPE or ENTITY declaration is
    refused before parsing, so no external entity is fetched and no entity is
    expanded (the billion laughs attack needs one). The standard library parser
    never fetches external entities anyway."""
    if len(data) > MAX_XML_BYTES:
        raise StatementError("The statement is larger than 20 MB.")
    head = data[:4096].decode("utf-8", "ignore").upper()
    if "<!DOCTYPE" in head or "<!ENTITY" in data.decode("utf-8", "ignore").upper():
        raise StatementError("The statement declares a DOCTYPE or ENTITY, which a camt.053 file never has.")
    try:
        return ET.fromstring(data)
    except ET.ParseError as e:
        raise StatementError(f"The XML is broken: {e}.")


def _signed(amount_el, ind: str | None) -> Decimal | None:
    if amount_el is None or not amount_el.text:
        return None
    v = Decimal(amount_el.text.strip())
    return -v if (ind or "").upper() == "DBIT" else v


def parse_camt053(data: bytes) -> Parsed:
    root = safe_xml(data)
    stmt = next((e for e in root.iter() if _local(e.tag) == "Stmt"), None)
    if stmt is None:
        raise StatementError("No Stmt element: this is not a camt.053 bank statement.")
    out = Parsed("camt053")
    acct = _child(stmt, "Acct")
    out.account = norm_account(_text(acct, "Id", "IBAN") or _text(acct, "Id", "Othr", "Id"))
    out.currency = _text(acct, "Ccy")
    for bal in (c for c in stmt if _local(c.tag) == "Bal"):
        code = _text(bal, "Tp", "CdOrPrtry", "Cd")
        amt = _child(bal, "Amt")
        value = _signed(amt, _text(bal, "CdtDbtInd"))
        when, _ = parse_date(_text(bal, "Dt", "Dt") or _text(bal, "Dt", "DtTm"))
        if code == "OPBD":
            out.opening, out.opening_date = value, when
            out.currency = out.currency or (amt.get("Ccy") if amt is not None else None)
        elif code == "CLBD":
            out.closing, out.closing_date = value, when
    for ntry in (c for c in stmt if _local(c.tag) == "Ntry"):
        if (_text(ntry, "Sts", "Cd") or _text(ntry, "Sts") or "BOOK").upper() != "BOOK":
            continue  # only booked entries move the balance
        amt_el = _child(ntry, "Amt")
        ind = _text(ntry, "CdtDbtInd")
        booked, _ = parse_date(_text(ntry, "BookgDt", "Dt") or _text(ntry, "BookgDt", "DtTm"))
        valued, _ = parse_date(_text(ntry, "ValDt", "Dt") or _text(ntry, "ValDt", "DtTm"))
        ccy = amt_el.get("Ccy") if amt_el is not None else out.currency
        txs = [t for d in ntry if _local(d.tag) == "NtryDtls" for t in d if _local(t.tag) == "TxDtls"]
        if len(txs) <= 1:
            tx = txs[0] if txs else None
            out.lines.append(_camt_line(tx, _signed(amt_el, ind), ccy, booked, valued, _text(ntry, "AcctSvcrRef"), ind))
            continue
        # a batch booking: one entry, several transactions, each with its own amount
        for tx in txs:
            t_amt = _child(tx, "Amt")
            t_ind = _text(tx, "CdtDbtInd") or ind
            out.lines.append(_camt_line(tx, _signed(t_amt if t_amt is not None else amt_el, t_ind),
                                        t_amt.get("Ccy") if t_amt is not None else ccy, booked, valued, _text(ntry, "AcctSvcrRef"), t_ind))
    out.lines = [ln for ln in out.lines if ln.amount is not None]
    return out


def _camt_line(tx, amount, ccy, booked, valued, entry_ref, ind) -> Line:
    party = "Cdtr" if (ind or "").upper() == "DBIT" else "Dbtr"
    parties = _child(tx, "RltdPties")
    name = _text(parties, party, "Pty", "Nm") or _text(parties, party, "Nm")
    account = _text(parties, f"{party}Acct", "Id", "IBAN") or _text(parties, f"{party}Acct", "Id", "Othr", "Id")
    rmt = _child(tx, "RmtInf")
    ustrd = [c.text.strip() for c in rmt if _local(c.tag) == "Ustrd" and c.text] if rmt is not None else []
    return Line(booking_date=booked, value_date=valued, amount=amount, currency=(ccy or "").upper(),
                end_to_end_id=clean_ref(_text(tx, "Refs", "EndToEndId")),
                bank_reference=clean_ref(_text(tx, "Refs", "AcctSvcrRef") or entry_ref),
                counterparty_name=clean_ref(name), counterparty_account=norm_account(account),
                description=clean_ref(" ".join(ustrd)))


# ---------- CSV and XLSX with a column mapping ----------

def _norm_header(v) -> str:
    return re.sub(r"[^a-z0-9/ ]+", " ", str(v or "").lower()).strip()


def guess_mapping(header: list) -> dict[str, int]:
    """Column index per field from header words; exact words win over partial ones."""
    names = [_norm_header(h) for h in header]
    out: dict[str, int] = {}
    for field_name, words in SYNONYMS.items():
        for i, n in enumerate(names):
            if n in words and i not in out.values():
                out[field_name] = i
                break
    # "value date" also matches booking_date's list; keep the first date column as the booking date
    if out.get("booking_date") == out.get("value_date"):
        out.pop("value_date", None)
    return out


def find_header(rows: list[list], mapping: dict | None) -> tuple[int, dict[str, int]]:
    """The first row (of the first 20) whose cells name a date and an amount."""
    for r, row in enumerate(rows[:20]):
        if mapping:
            names = [_norm_header(h) for h in row]
            cols = {k: names.index(_norm_header(v)) for k, v in mapping.items()
                    if k in SYNONYMS and _norm_header(v) in names}
        else:
            cols = guess_mapping(row)
        if "booking_date" in cols and ({"amount"} <= set(cols) or {"debit", "credit"} & set(cols)):
            return r, cols
    raise StatementError("No header row with a date and an amount (or debit and credit) column was found. Save a column mapping for this bank.")


def parse_table(rows: list[list], mapping: dict | None = None, day_first: bool = True, currency: str | None = None) -> Parsed:
    """rows: cell values from a CSV or a worksheet. mapping: {field: header text} saved for this bank."""
    hr, cols = find_header(rows, mapping)
    out = Parsed("table", currency=currency)

    def cell(row, key):
        i = cols.get(key)
        return row[i] if i is not None and i < len(row) else None

    for row in rows[hr + 1:]:
        if not any(v not in (None, "") for v in row):
            continue
        text = " ".join(str(v) for v in row if v is not None)
        when, _ = parse_date(cell(row, "booking_date"), day_first)
        if OPENING.search(text) or CLOSING.search(text):
            bal = signed_amount(cell(row, "balance")) if "balance" in cols else None
            bal = bal if bal is not None else signed_amount(cell(row, "amount") or cell(row, "credit") or cell(row, "debit"))
            if OPENING.search(text):
                out.opening, out.opening_date = bal, when
            else:
                out.closing, out.closing_date = bal, when
            continue
        if "amount" in cols:
            amount = signed_amount(cell(row, "amount"), cell(row, "direction"))
        else:
            out_amt, in_amt = signed_amount(cell(row, "debit")), signed_amount(cell(row, "credit"))
            amount = -abs(out_amt) if out_amt else (abs(in_amt) if in_amt else None)
        if amount is None or when is None:
            continue  # a sub-total, a page footer or an empty line
        ccy = parse_currency(str(cell(row, "currency") or ""))[0] or parse_currency(str(cell(row, "amount") or cell(row, "debit") or cell(row, "credit") or ""))[0] or currency
        value_date = parse_date(cell(row, "value_date"), day_first)[0] if "value_date" in cols else None
        out.lines.append(Line(booking_date=when, value_date=value_date, amount=amount, currency=(ccy or "").upper(),
                              end_to_end_id=clean_ref(cell(row, "end_to_end_id")), bank_reference=clean_ref(cell(row, "bank_reference")),
                              counterparty_name=clean_ref(cell(row, "counterparty_name")),
                              counterparty_account=norm_account(cell(row, "counterparty_account")),
                              description=clean_ref(cell(row, "description")),
                              raw={k: str(cell(row, k)) for k in cols if cell(row, k) is not None}))
        out.currency = out.currency or (ccy or None)
    return out


# ---------- checks shared by every format ----------

def balance_check(p: Parsed) -> dict:
    """Opening plus every movement must equal closing, to the paisa."""
    if p.opening is None or p.closing is None:
        return {"checked": False, "ok": None, "difference": None}
    moved = sum((ln.amount for ln in p.lines), Decimal("0"))
    diff = (p.opening + moved - p.closing).quantize(Decimal("0.01"))
    return {"checked": True, "ok": diff == 0, "difference": str(diff)}


def fingerprints(account: str | None, lines: list[Line]) -> list[str]:
    """A stable id per line, so a statement uploaded twice, or two statements that
    overlap, add each bank line once. Identical lines on the same day are told
    apart by their place among the identical ones (first, second, ...)."""
    seen: dict[str, int] = {}
    out = []
    for ln in lines:
        key = "|".join(str(x or "") for x in (account, ln.booking_date, f"{ln.amount:.2f}", ln.currency, ln.bank_reference,
                                               ln.end_to_end_id, ln.counterparty_account, ln.description))
        seen[key] = seen.get(key, 0) + 1
        out.append(hashlib.sha256(f"{key}#{seen[key]}".encode("utf-8")).hexdigest())
    return out
