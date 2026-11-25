"""VDS and TDS arithmetic at its edges. The rates are the demo values in config/withholding.yaml."""
from decimal import Decimal as D

from app.pipeline.withholding import applies, compute, rates


def test_a_consultancy_bill_withholds_vds_and_tds_on_the_value_without_vat():
    assert rates()["vds"]["S032_consultancy"]["rate"] == 0.15 and rates()["tds"]["consultancy_company"]["rate"] == 0.075
    w = compute(D("115000.00"), D("115000.00"), D("15000.00"), "S032_consultancy", "consultancy_company")
    assert (w.base, w.vds, w.tds, w.net) == (D("100000.00"), D("15000.00"), D("7500.00"), D("92500.00"))


def test_rounding_is_half_up_to_the_paisa():
    # 0.10 x 5% = 0.005, which rounds up to one paisa
    w = compute(D("0.10"), D("0.10"), None, None, "supply_general")
    assert w.tds == D("0.01")
    # 33.33 x 7.5% = 2.49975
    assert compute(D("33.33"), D("33.33"), D("0"), None, "consultancy_company").tds == D("2.50")


def test_no_proof_of_return_raises_tds_by_half():
    with_psr = compute(D("1000.00"), D("1000.00"), None, None, "supply_general", has_psr=True)
    without = compute(D("1000.00"), D("1000.00"), None, None, "supply_general", has_psr=False)
    assert (with_psr.tds, without.tds) == (D("50.00"), D("75.00"))


def test_none_and_unknown_codes_withhold_nothing():
    w = compute(D("500.00"), D("500.00"), D("65.22"), "none", "not-a-code")
    assert (w.vds, w.tds, w.net) == (D("0.00"), D("0.00"), D("500.00"))


def test_after_a_credit_note_the_net_starts_from_what_is_still_due():
    w = compute(D("90000.00"), D("115000.00"), D("15000.00"), "S032_consultancy", None)
    assert (w.gross, w.vds, w.net) == (D("90000.00"), D("15000.00"), D("75000.00"))


def test_only_taka_payments_are_withheld():
    assert applies("BDT") and not applies("EUR") and not applies(None)
