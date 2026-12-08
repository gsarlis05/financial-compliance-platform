"""The corporate tax pack's rule cases (M9-2, #315), run through the projection engine's tax book
(``tax.TaxBook``) with a rule set as its data file states it.

A case is one tax year with an even profit each month, from a cut-over at the end of the previous
year, with any losses brought forward. The year's other rule sets (for the years the losses arose)
are the data files' own.
"""

from datetime import date
from decimal import Decimal
from typing import Any

from fcp.modules.taxrules.api import TaxRules, rule_sets_from_data

from .tax import ZERO, TaxBook, TaxInputs, TaxYearRule


def _rule(r: TaxRules, year: int) -> TaxYearRule:
    return TaxYearRule(year=year, rate=r.rate, carry_years=r.loss_carryforward_years,
                       instalments=tuple(r.instalment_dates(year)),
                       final_date=r.final_payment_date(year), rule_id=r.id,
                       verified=r.verified)  # fmt: skip


def run(version: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """Inputs: ``year``, ``monthly_profit`` (profit before tax each month; negative for a loss)
    and optionally ``losses_bf`` ({year arisen: amount})."""
    year = int(inputs["year"])
    known = rule_sets_from_data(version.split(":", 1)[0])
    [rule] = [r for r in known if r.id == version]
    if not rule.covers(date(year, rule.tax_year_start_month, 1)):
        raise ValueError(f"{version} does not cover the tax year {year}")
    losses = {int(y): Decimal(v) for y, v in inputs.get("losses_bf", {}).items()}
    rules = {y: _rule(r, y) for y in losses for r in known if r.covers(date(y, 1, 1))}
    rules[year] = _rule(rule, year)
    book = TaxBook(TaxInputs(rules=rules, losses_bf=losses), date(year - 1, 12, 31),
                   date(year, 1, 1), ZERO, ZERO)  # fmt: skip
    profit = Decimal(inputs["monthly_profit"])
    tax, provisional, last = ZERO, [], None
    for month in range(1, 13):
        last = book.step(date(year, month, 1), pbt=profit, da=ZERO, adjustment=ZERO,
                         new_allowances=ZERO, qualifying_dep=ZERO)  # fmt: skip
        tax += last.current
        provisional += [[f"{year}-{month:02d}", f"{p.amount:.2f}"]
                        for p in last.payments if p.kind == "PROVISIONAL"]  # fmt: skip
    assert last is not None  # noqa: S101 (twelve months)
    return {
        "taxable_profit": f"{last.taxable_ytd:.2f}",
        "tax": f"{tax:.2f}",
        "provisional": provisional,
        "losses_used": f"{last.losses_used:.2f}",
        "losses_arising": f"{last.losses_arising:.2f}",
        "final_payment_date": rule.final_payment_date(year).isoformat(),
    }
