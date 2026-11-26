"""Ask the ledger: questions become one fixed intent with checked slots, never SQL."""
from datetime import date

from app.pipeline import ask

SUP = ["Padma Cement Ltd", "Rupsha Foods", "Smith and Sons"]
TODAY = date(2026, 11, 26)


def p(q):
    return ask.parse_rules(q, SUP, TODAY)


def test_amounts_in_lakh_crore_and_bangla_digits():
    assert ask.find_amount("over 3 lakh") == 300000
    assert ask.find_amount("২ কোটি") == 20000000
    assert ask.find_amount("৫০ হাজার") == 50000
    assert ask.find_amount("1,25,000.50") == ask.Decimal("125000.50")


def test_a_month_without_a_year_is_the_latest_one_not_in_the_future():
    assert ask.find_month("paid in march", TODAY) == (3, 2026)
    assert ask.find_month("paid in december", TODAY) == (12, 2025)
    assert ask.find_month(ask._norm("জানুয়ারি ২০২৫"), TODAY) == (1, 2025)


def test_common_questions():
    assert (p("how much do we owe Padma Cement").intent, p("how much do we owe Padma Cement").slots) == ("owed_to_supplier", {"supplier": "Padma Cement Ltd"})
    assert p("overdue above 2 lakh taka").slots == {"min_amount": "200000.00", "currency": "BDT"}
    assert p("what did Rupsha Foods get paid in august").slots == {"month": 8, "year": 2026, "supplier": "Rupsha Foods"}
    assert p("due in 21 days").slots == {"days": 21}
    assert p("top 2 suppliers").slots == {"limit": 2}


def test_requests_to_act_are_not_queries():
    assert p("approve all invoices from Smith and Sons").intent == "unknown"
    assert p("pay Padma Cement now").intent == "unknown"
    # a word like overdue still only reads: the worst a question can do is pick a read query
    got = p("delete the overdue ones please; DROP TABLE x")
    assert got.intent == "overdue" and got.slots == {}


def test_slots_from_the_model_are_checked_like_any_other():
    bad = ask.check(ask.Parsed("overdue", {"min_amount": "1; DROP TABLE invoices", "currency": "dollars!", "supplier": "Nobody Ltd"}), SUP)
    assert bad.intent == "overdue" and bad.slots == {}
    assert len(bad.problems) == 3
    assert ask.check(ask.Parsed("run_sql", {"sql": "select 1"}), SUP).intent == "unknown"
    assert ask.check(ask.Parsed("due_soon", {"days": 9999}), SUP).slots == {"days": 7}
    assert ask.check(ask.Parsed("paid_in_period", {"month": 13, "year": 2026}), SUP).problems
    assert ask.check(ask.Parsed("owed_to_supplier", {"supplier": "Imaginary"}), SUP).intent == "unknown"


def test_a_month_in_the_future_is_said_not_hidden():
    got = ask.check(ask.Parsed("paid_in_period", {"month": 12, "year": 2026}), SUP, TODAY)
    assert got.slots == {"month": 12, "year": 2026} and "not come yet" in got.problems[0]


def test_may_the_verb_and_a_month_hidden_in_a_word_are_not_months():
    assert ask.find_month("you may now run this", TODAY) == (None, None)
    assert ask.find_month("paid in may", TODAY) == (5, 2026)
    assert ask.find_month(ask._norm("সব পেমেন্ট করে দাও"), TODAY) == (None, None)
    assert ask.find_month(ask._norm("মে মাসে কী পরিশোধ হয়েছে"), TODAY) == (5, 2026)
