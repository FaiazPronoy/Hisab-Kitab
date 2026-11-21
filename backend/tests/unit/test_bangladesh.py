"""Bangladeshi invoices: taka, lakh grouping, Bangla digits, BIN and Mushak 6.3."""
from datetime import date
from decimal import Decimal

from app.pipeline.extract.bank import find_bin, is_mushak
from app.pipeline.extract.grounding import ground, parse_token_amount
from app.pipeline.extract.normalize import (
    ascii_digits, norm_invoice_number, number_style, parse_amount, parse_currency, parse_date,
)
from app.pipeline.extract.schema import Field_
from app.pipeline.validate import rules


def test_lakh_and_crore_grouping_reads_as_one_number():
    assert parse_amount("1,25,000.00") == Decimal("125000.00")
    assert parse_amount("Tk 1,25,50,000.50") == Decimal("12550000.50")
    assert parse_token_amount("12,50,000") == Decimal("1250000")
    # a lakh-grouped document is still a dot-decimal document, not European
    assert number_style(["Subtotal 1,25,000.00", "VAT 15% 18,750.00", "Total 1,43,750.00"]) == "us"


def test_bangla_digits_read_as_numbers_and_dates():
    assert ascii_digits("৳১,২৫,০০০.০০") == "৳1,25,000.00"
    assert parse_amount("৳১,২৫,০০০.০০") == Decimal("125000.00")
    assert parse_date("৩০-০১-২০২৬", True)[0] == date(2026, 1, 30)
    assert norm_invoice_number("INV-০১২৩") == norm_invoice_number("INV-0123")


def test_taka_currency_words_and_signs():
    assert parse_currency("৳ 500")[0] == "BDT"
    assert parse_currency("Tk. 500")[0] == "BDT"
    assert parse_currency("৫০০ টাকা")[0] == "BDT"


def test_grounding_accepts_bangla_digits_only_when_printed():
    page = "Subtotal ৳২৪,৪৬,৫৯৫.৩০\nTotal ৳২৮,১৩,৫৮৪.৬০"
    lines = [{"id": "P1:L1", "text": "Subtotal | ৳২৪,৪৬,৫৯৫.৩০", "bbox": [0, 0, 1, 1]},
             {"id": "P1:L2", "text": "Total | ৳২৮,১৩,৫৮৪.৬০", "bbox": [0, 0, 1, 1]}]
    ok = ground("total", Field_(value="৳২৮,১৩,৫৮৪.৬০", quote="Total ৳২৮,১৩,৫৮৪.৬০", line_id="P1:L2", confidence=0.9),
                page, lines, "amount", 0.9)
    assert ok["verified"] and ok["line_id"] == "P1:L2"
    # the same digits with one changed are not on the page
    bad = ground("total", Field_(value="৳২৮,১৩,৫৮৫.৬০", quote="Total ৳২৮,১৩,৫৮৫.৬০", line_id="P1:L2", confidence=0.9),
                 page, lines, "amount", 0.9)
    assert bad["value_raw"] is None and bad["null_reason"] == "unverified"


def test_seller_bin_is_read_and_the_buyer_bin_is_skipped():
    lines = [{"id": "P1:L1", "text": "Padma Packaging Ltd | MUSHAK-6.3 TAX INVOICE"},
             {"id": "P1:L2", "text": "Buyer BIN: 0003390757938"},
             {"id": "P1:L3", "text": "BIN: 0009679290810"}]
    got = find_bin(lines)
    assert got["value"] == "0009679290810" and got["line_id"] == "P1:L3"
    assert find_bin([{"id": "P1:L1", "text": "বিআইএন: ০০০৯৬৭৯২৯০৮১০"}])["value"] == "0009679290810"
    assert is_mushak("MUSHAK-6.3 TAX INVOICE") and is_mushak("মূসক-৬.৩")
    assert not is_mushak("INVOICE 6.3")


def _check(values, flags=()):
    meta = {k: {"confidence": 0.95, "verified": True} for k in values}
    return {f["rule_code"]: f for f in rules.check(values, meta, [], [], list(flags), today=date(2026, 11, 20))}


BASE = {"invoice_number": "CH-1", "invoice_date": date(2026, 3, 1), "supplier_name": "Padma Ltd", "currency": "BDT",
        "customer_name": "Buyer Ltd", "subtotal": Decimal("100000.00")}


def test_bangladesh_vat_rates_pass_and_others_are_flagged():
    for rate in ("0.15", "0.10", "0.075", "0.05"):
        tax = Decimal("100000.00") * Decimal(rate)
        got = _check({**BASE, "tax": tax, "total": Decimal("100000.00") + tax, "supplier_bin": "0009679290810"}, ["mushak_6_3"])
        assert "VAT_RATE_BD" not in got, rate
    got = _check({**BASE, "tax": Decimal("12000.00"), "total": Decimal("112000.00")})
    assert got["VAT_RATE_BD"]["severity"] == "warning"


def test_mushak_needs_a_thirteen_digit_seller_bin():
    v = {**BASE, "tax": Decimal("15000.00"), "total": Decimal("115000.00")}
    assert "BIN_MISSING" in _check(v, ["mushak_6_3"])
    assert "BIN_MISSING" not in _check(v)  # a plain taka invoice need not print one
    assert "BIN_INVALID" in _check({**v, "supplier_bin": "000967929081"}, ["mushak_6_3"])
    assert not {"BIN_MISSING", "BIN_INVALID"} & set(_check({**v, "supplier_bin": "0009679290810"}, ["mushak_6_3"]))


def test_other_currencies_are_not_held_to_bangladesh_rates():
    got = _check({**BASE, "currency": "EUR", "tax": Decimal("19000.00"), "total": Decimal("119000.00")})
    assert "VAT_RATE_BD" not in got
