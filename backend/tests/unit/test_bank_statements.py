"""Reading bank statements: camt.053, Bangladeshi CSV exports, balances,
stable line fingerprints and XML that tries to attack the parser."""
from datetime import date
from decimal import Decimal

import pytest

from app.pipeline.reconcile import statements as st

CAMT = b"""<?xml version="1.0" encoding="utf-8"?>
<Document xmlns="urn:iso:std:iso:20022:tech:xsd:camt.053.001.08">
 <BkToCstmrStmt><GrpHdr><MsgId>M1</MsgId></GrpHdr>
  <Stmt><Id>S1</Id>
   <Acct><Id><IBAN>DE89 3704 0044 0532 0130 00</IBAN></Id><Ccy>EUR</Ccy></Acct>
   <Bal><Tp><CdOrPrtry><Cd>OPBD</Cd></CdOrPrtry></Tp><Amt Ccy="EUR">1000.00</Amt><CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>2026-11-01</Dt></Dt></Bal>
   <Bal><Tp><CdOrPrtry><Cd>CLBD</Cd></CdOrPrtry></Tp><Amt Ccy="EUR">650.50</Amt><CdtDbtInd>CRDT</CdtDbtInd><Dt><Dt>2026-11-02</Dt></Dt></Bal>
   <Ntry><Amt Ccy="EUR">400.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts><Cd>BOOK</Cd></Sts>
    <BookgDt><Dt>2026-11-02</Dt></BookgDt><ValDt><Dt>2026-11-02</Dt></ValDt><AcctSvcrRef>MB1</AcctSvcrRef>
    <NtryDtls><TxDtls><Refs><EndToEndId>HKABC123</EndToEndId></Refs>
     <RltdPties><Cdtr><Pty><Nm>Padma Traders Ltd</Nm></Pty></Cdtr><CdtrAcct><Id><IBAN>GB33BUKB20201555555555</IBAN></Id></CdtrAcct></RltdPties>
     <RmtInf><Ustrd>Invoice INV-77</Ustrd></RmtInf></TxDtls></NtryDtls></Ntry>
   <Ntry><Amt Ccy="EUR">50.50</Amt><CdtDbtInd>CRDT</CdtDbtInd><Sts><Cd>BOOK</Cd></Sts>
    <BookgDt><Dt>2026-11-02</Dt></BookgDt><NtryDtls><TxDtls><Refs><EndToEndId>NOTPROVIDED</EndToEndId></Refs></TxDtls></NtryDtls></Ntry>
   <Ntry><Amt Ccy="EUR">99.00</Amt><CdtDbtInd>DBIT</CdtDbtInd><Sts><Cd>PDNG</Cd></Sts><BookgDt><Dt>2026-11-02</Dt></BookgDt></Ntry>
  </Stmt></BkToCstmrStmt></Document>"""


def test_camt053_reads_balances_entries_and_references():
    p = st.parse_camt053(CAMT)
    assert p.account == "DE89370400440532013000" and p.currency == "EUR"
    assert (p.opening, p.closing) == (Decimal("1000.00"), Decimal("650.50"))
    # the pending entry is left out: only booked entries move the balance
    assert [ln.amount for ln in p.lines] == [Decimal("-400.00"), Decimal("50.50")]
    out = p.lines[0]
    assert (out.end_to_end_id, out.bank_reference, out.counterparty_name) == ("HKABC123", "MB1", "Padma Traders Ltd")
    assert out.counterparty_account == "GB33BUKB20201555555555" and out.description == "Invoice INV-77"
    assert out.booking_date == date(2026, 11, 2)
    assert p.lines[1].end_to_end_id is None  # NOTPROVIDED is no reference
    assert st.balance_check(p) == {"checked": True, "ok": True, "difference": "0.00"}


def test_a_balance_that_does_not_add_up_is_flagged():
    p = st.parse_camt053(CAMT.replace(b">650.50<", b">700.00<"))
    assert st.balance_check(p) == {"checked": True, "ok": False, "difference": "-49.50"}


@pytest.mark.parametrize("bad", [
    b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY a "aaaa"><!ENTITY b "&a;&a;&a;&a;">]><Document>&b;</Document>',
    b'<?xml version="1.0"?><!DOCTYPE d [<!ENTITY x SYSTEM "file:///etc/passwd">]><Document>&x;</Document>',
    b'<Document><Stmt><!ENTITY late "x"></Stmt></Document>',
])
def test_xml_with_a_doctype_or_entity_is_refused(bad):
    with pytest.raises(st.StatementError, match="DOCTYPE or ENTITY"):
        st.parse_camt053(bad)


def test_broken_xml_says_so():
    with pytest.raises(st.StatementError, match="broken"):
        st.parse_camt053(b"<Document><Stmt>")


def test_a_bangladeshi_csv_with_lakh_bangla_digits_and_dr_cr():
    rows = [
        ["Sonali Bank PLC", None, None, None, None],
        ["Txn Date", "Particulars", "Withdrawal", "Deposit", "Balance"],
        ["01/11/2026", "Opening balance", None, None, "Tk 5,00,000.00"],
        ["02/11/2026", "EFT Padma Traders INV-77 HKABC", "1,25,000.50", None, "3,74,999.50"],
        ["০৩/১১/২০২৬", "Cheque deposit", None, "৳১০,০০০.০০", "3,84,999.50"],
        ["03/11/2026", "Closing balance", None, None, "3,84,999.50"],
    ]
    p = st.parse_table(rows, None, day_first=True, currency="BDT")
    assert [(ln.booking_date, ln.amount) for ln in p.lines] == [
        (date(2026, 11, 2), Decimal("-125000.50")), (date(2026, 11, 3), Decimal("10000.00"))]
    assert all(ln.currency == "BDT" for ln in p.lines)
    assert (p.opening, p.closing) == (Decimal("500000.00"), Decimal("384999.50"))
    assert st.balance_check(p)["ok"] is True


def test_one_signed_amount_column_with_dr_and_cr_markers_and_a_saved_mapping():
    rows = [["Value Dt", "Narrative", "Amt", "Ccy"],
            ["2026-11-02", "Payment to Meghna Steel", "25,000.00 Dr", "BDT"],
            ["2026-11-02", "Refund", "1,500.00 Cr", "BDT"]]
    mapping = {"booking_date": "Value Dt", "description": "Narrative", "amount": "Amt", "currency": "Ccy"}
    p = st.parse_table(rows, mapping)
    assert [ln.amount for ln in p.lines] == [Decimal("-25000.00"), Decimal("1500.00")]


def test_a_statement_without_a_date_and_amount_header_is_refused():
    with pytest.raises(st.StatementError, match="header"):
        st.parse_table([["foo", "bar"], ["1", "2"]])


def test_fingerprints_are_stable_and_keep_identical_lines_apart():
    a = st.Line(date(2026, 11, 2), Decimal("-10.00"), "BDT", description="Bank charge")
    b = st.Line(date(2026, 11, 2), Decimal("-10.00"), "BDT", description="Bank charge")
    first = st.fingerprints("ACC1", [a, b])
    assert first[0] != first[1]
    # the same statement uploaded again gives the same ids, so nothing is added twice
    assert st.fingerprints("ACC1", [a, b]) == first
    # an overlapping statement that repeats the first line maps it to the same id
    assert st.fingerprints("ACC1", [a])[0] == first[0]
