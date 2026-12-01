"""Each matching rule, and each case that must stay an exception."""
from datetime import date
from decimal import Decimal as D

from app.pipeline.reconcile.bank import BankLine, Pay, match, stale

DAY = date(2026, 11, 10)


def pay(n, amount="1000.00", ccy="BDT", status="sent", run="R1", name="Padma Traders Ltd", account="BD001", number=None):
    return Pay(id=f"P{n}", run_id=run, end_to_end_id=f"HK{n:032d}", amount=D(amount), currency=ccy, status=status,
               creditor_name=name, creditor_account=account, invoice_number=number or f"INV-{n}",
               file_made_on=date(2026, 11, 8), sent_on=date(2026, 11, 9))


def line(amount, ref=None, ccy="BDT", when=DAY, name=None, account=None, text=None, n=1):
    return BankLine(id=f"L{n}", booking_date=when, amount=D(amount), currency=ccy, end_to_end_id=ref,
                    counterparty_name=name, counterparty_account=account, description=text)


def one(lines, pays):
    return match(lines, pays)[0]


def test_tier1_reference_amount_and_currency_confirm():
    p = pay(1)
    d = one([line("-1000.00", p.end_to_end_id, account="BD001")], [p])
    assert (d.action, d.tier, d.item_ids) == ("confirm", "1", ["P1"])


def test_tier1_with_a_bank_fee_taken_off_is_an_exception():
    p = pay(1)
    d = one([line("-1010.00", p.end_to_end_id)], [p])
    assert (d.action, d.problem) == ("exception", "amount_mismatch") and d.evidence["difference"] == "10.00"


def test_wrong_currency_wrong_account_and_early_date_are_exceptions():
    p = pay(1)
    assert one([line("-1000.00", p.end_to_end_id, ccy="USD")], [p]).problem == "wrong_currency"
    assert one([line("-1000.00", p.end_to_end_id, account="BD999")], [p]).problem == "wrong_beneficiary"
    assert one([line("-1000.00", p.end_to_end_id, when=date(2026, 11, 1))], [p]).problem == "dated_before_file"


def test_a_second_debit_for_the_same_payment_is_a_duplicate():
    p = pay(1)
    first, second = match([line("-1000.00", p.end_to_end_id, n=1), line("-1000.00", p.end_to_end_id, n=2)], [p])
    assert first.action == "confirm" and (second.action, second.problem) == ("exception", "duplicate_debit")
    p.status = "confirmed"
    assert one([line("-1000.00", p.end_to_end_id)], [p]).problem == "duplicate_debit"


def test_tier2_invoice_number_with_one_candidate_confirms():
    p = pay(7, number="CH-2026-24162")
    d = one([line("-1000.00", None, name="PADMA TRADERS LIMITED", text="EFT CH-2026-24162 payment")], [p])
    assert (d.action, d.tier) == ("confirm", "2")


def test_tier2_with_two_candidates_is_never_confirmed():
    a, b = pay(1, number="INV-55"), pay(2, number="INV-55")
    d = one([line("-1000.00", None, account="BD001", text="INV-55")], [a, b])
    assert (d.action, d.problem) == ("exception", "two_matches")


def test_tier2_with_a_weak_name_and_no_account_is_an_exception():
    p = pay(3, number="INV-3")
    d = one([line("-1000.00", None, name="Someone Else Co", text="INV-3")], [p])
    assert d.action == "exception"


def test_tier3_is_only_a_suggestion():
    p = pay(4)
    d = one([line("-1000.00", None, name="Padma Traders")], [p])
    assert (d.action, d.tier) == ("suggest", "3")


def test_tier3_two_lookalikes_is_an_exception():
    d = one([line("-1000.00", None, name="Padma Traders")], [pay(4, run="R1"), pay(5, run="R2")])
    assert (d.action, d.problem) == ("exception", "two_matches")


def test_bulk_debit_for_a_whole_run_confirms_when_nothing_else_fits():
    items = [pay(1, "300.00", run="R9", name="A Ltd"), pay(2, "700.00", run="R9", name="B Ltd")]
    d = one([line("-1000.00", None, name="Bulk transfer")], items)
    assert (d.action, d.tier, sorted(d.item_ids)) == ("confirm", "bulk", ["P1", "P2"])


def test_bulk_debit_that_two_runs_could_explain_is_a_suggestion():
    items = [pay(1, "300.00", run="R8"), pay(2, "700.00", run="R8"), pay(3, "400.00", run="R9"), pay(4, "600.00", run="R9")]
    d = one([line("-1000.00", None, name="Bulk transfer")], items)
    assert (d.action, d.tier) == ("suggest", "bulk")


def test_a_debit_with_no_payment_is_reported():
    d = one([line("-55.00", None, name="Unknown")], [pay(1)])
    assert (d.action, d.problem) == ("unmatched", "no_payment_record")


def test_money_coming_back_returns_or_fails_the_payment():
    p = pay(1, status="confirmed")
    assert one([line("1000.00", p.end_to_end_id)], [p]).action == "return"
    q = pay(2)
    assert one([line("1000.00", None, text=f"RETURN {q.end_to_end_id} account closed")], [q]).action == "fail"
    assert one([line("250.00", None, text="customer receipt")], [p]).action == "ignore"


def test_payments_sent_long_ago_and_never_confirmed_are_listed():
    old = pay(1)
    old.sent_on = date(2026, 11, 1)
    assert [p.id for p in stale([old, pay(2)], DAY, 5)] == ["P1"]


def test_a_reference_printed_inside_the_text_counts_when_it_is_the_only_one():
    p, q = pay(1), pay(2, amount="500.00")
    d = one([line("-1000.00", text=f"FT TO PADMA {p.end_to_end_id} CHQ")], [p, q])
    assert (d.action, d.tier, d.item_ids) == ("confirm", "1", ["P1"])
    d = one([line("-1010.00", text=f"FT {p.end_to_end_id}")], [pay(1), q])
    assert (d.action, d.problem) == ("exception", "amount_mismatch")
    both = one([line("-1500.00", text=f"{p.end_to_end_id} {q.end_to_end_id}")], [pay(1), q])
    assert both.tier != "1"
