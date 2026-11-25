"""VAT deducted at source (VDS) and tax deducted at source (TDS) on a supplier
payment in Bangladesh. The rates are demo values in config/withholding.yaml.

  base = invoice total less its VAT
  VDS  = base x the supplier's VDS rate
  TDS  = base x the supplier's TDS rate, half as much again without PSR
  net  = what is paid less VDS and TDS

Every figure is Decimal, rounded half up to the paisa."""
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

import yaml

from app.core.config import CONFIG_DIR

PAISA = Decimal("0.01")


@lru_cache
def rates() -> dict:
    with open(CONFIG_DIR / "withholding.yaml", encoding="utf-8") as f:
        return yaml.safe_load(f)


@dataclass
class Withheld:
    gross: Decimal  # what is paid before withholding
    base: Decimal
    vds_rate: Decimal
    vds: Decimal
    tds_rate: Decimal
    tds: Decimal
    net: Decimal  # what the bank sends


def _rate(kind: str, code: str | None) -> Decimal:
    table = rates()[kind]
    if not code or code not in table:
        return Decimal("0")
    return Decimal(str(table[code]["rate"]))


def compute(pay: Decimal, total: Decimal, vat: Decimal | None, vds_code: str | None, tds_code: str | None,
            has_psr: bool = True) -> Withheld:
    """pay: what would be paid without withholding (the total, or less after credit notes)."""
    base = (abs(total) - abs(vat or Decimal("0"))).quantize(PAISA, ROUND_HALF_UP)
    vds_rate = _rate("vds", vds_code)
    tds_rate = _rate("tds", tds_code)
    if not has_psr:
        tds_rate = tds_rate * (1 + Decimal(str(rates()["no_psr_uplift"])))
    vds = (base * vds_rate).quantize(PAISA, ROUND_HALF_UP)
    tds = (base * tds_rate).quantize(PAISA, ROUND_HALF_UP)
    gross = pay.quantize(PAISA, ROUND_HALF_UP)
    return Withheld(gross, base, vds_rate, vds, tds_rate, tds, gross - vds - tds)


def applies(currency: str | None) -> bool:
    return (currency or "") == rates()["currency"]
