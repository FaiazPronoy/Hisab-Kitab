"""Rates an admin types in, and What is due and the ageing shown in taka with each rate beside its figure."""
from decimal import ROUND_HALF_UP, Decimal

import pytest
from sqlalchemy import delete

from app.db.models import FxRate
from app.db.session import SessionLocal
from tests.integration.test_approval_rules import _make_admin
from tests.integration.test_product import _approved, users_and_login  # noqa: F401  (fixture)

pytestmark = pytest.mark.usefixtures("db_ready")


def test_rates_give_taka_equivalents_with_their_date(client, H, users_and_login, tmp_path):  # noqa: F811
    clerk, boss = users_and_login
    _make_admin("boss1")
    H = boss
    with SessionLocal() as db:
        db.execute(delete(FxRate))
        db.commit()
    _approved(client, H, tmp_path, 2200, supplier_name="Rate Test Gmbh", currency="EUR", due_date="2026-11-05")
    _approved(client, H, tmp_path, 2201, supplier_name="Rate Test Uk Ltd", currency="GBP", due_date="2026-11-05")
    assert client.post("/api/v1/fx-rates", headers=clerk, json={"currency": "EUR", "rate_to_bdt": "130", "rate_date": "2026-11-01"}).status_code == 403
    assert client.post("/api/v1/fx-rates", headers=H, json={"currency": "BDT", "rate_to_bdt": "1", "rate_date": "2026-11-01"}).status_code == 422
    assert client.post("/api/v1/fx-rates", headers=H, json={"currency": "EUR", "rate_to_bdt": "0", "rate_date": "2026-11-01"}).status_code == 422
    for rate, day in (("130.25", "2026-11-01"), ("131.5", "2026-11-20")):
        assert client.post("/api/v1/fx-rates", headers=H, json={"currency": "EUR", "rate_to_bdt": rate, "rate_date": day,
                                                                 "source": "demo value"}).status_code == 201
    try:
        early = client.get("/api/v1/reports/ageing?as_of=2026-11-10", headers=H).json()
        late = client.get("/api/v1/reports/ageing?as_of=2026-12-01", headers=H).json()
        for r, rate, day in ((early, "130.25", "2026-11-01"), (late, "131.5", "2026-11-20")):
            eur = r["bdt"]["currencies"]["EUR"]
            assert eur["rate"] == rate and eur["rate_date"] == day
            want = (Decimal(r["currencies"]["EUR"]["total"]) * Decimal(rate)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
            assert Decimal(eur["total"]) == want
            assert "GBP" in r["bdt"]["missing"] and "GBP" not in r["bdt"]["currencies"]
            assert Decimal(r["bdt"]["total"]) == sum(Decimal(c["total"]) for c in r["bdt"]["currencies"].values())

        due = client.get("/api/v1/payables?today=2026-12-01", headers=H).json()
        line = next(x for x in due["bdt"]["overdue"]["lines"] if x["currency"] == "EUR")
        assert line["rate"] == "131.5" and line["rate_date"] == "2026-11-20"
        assert Decimal(line["bdt"]) == (Decimal(due["overdue"]["totals"]["EUR"]) * Decimal("131.5")).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        assert "GBP" in due["bdt"]["net"]["missing"]
        assert [x["rate_to_bdt"] for x in client.get("/api/v1/fx-rates", headers=H).json() if x["currency"] == "EUR"] == ["131.5", "130.25"]
    finally:
        with SessionLocal() as db:
            db.execute(delete(FxRate))
            db.commit()
