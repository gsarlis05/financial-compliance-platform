"""The payroll pack's rule cases (M9-2, #315): a month's payslip, or the income tax on a year's
income, with a rule set as its data file states it."""

from decimal import Decimal
from typing import Any

from fcp.modules.taxrules.api import payroll_rules_from_data

from .calc import Employment, Pay, YearToDate, income_tax, payslip


def _d(value: Any) -> Decimal:
    return Decimal(str(value))


def run(version: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """Inputs: ``income_tax_on`` (a year's taxable income), or a month: ``month`` (1 to 12),
    ``monthly_salary``, ``pay`` (salary, overtime, bonus, thirteenth, benefits), and optionally
    ``thirteenth_salary``, ``holiday_fund_exempt``, ``annual_deductions`` and ``year_to_date``
    (taxable, paye, ghs_base, thirteenth_paid). Each contribution is an output of its own,
    named CODE/PAYER (e.g. SI/EMPLOYEE)."""
    rules = payroll_rules_from_data(version)
    if "income_tax_on" in inputs:
        return {"income_tax": f"{income_tax(rules, _d(inputs['income_tax_on'])):.2f}"}
    pay = Pay(**{k: _d(v) for k, v in inputs["pay"].items()})
    work = Employment(_d(inputs["monthly_salary"]), bool(inputs.get("thirteenth_salary")),
                      bool(inputs.get("holiday_fund_exempt")),
                      annual_deductions=_d(inputs.get("annual_deductions", "0")))  # fmt: skip
    y = inputs.get("year_to_date", {})
    ytd = YearToDate(_d(y.get("taxable", "0")), _d(y.get("paye", "0")),
                     _d(y.get("ghs_base", "0")), bool(y.get("thirteenth_paid")))  # fmt: skip
    slip = payslip(rules, work, int(inputs["month"]), pay, ytd)
    return {
        **{f"{ln.code}/{ln.payer}": f"{ln.amount:.2f}" for ln in slip.lines},
        "gross": f"{slip.gross:.2f}",
        "taxable": f"{slip.taxable:.2f}",
        "annual_taxable_estimate": f"{slip.annual_taxable_estimate:.2f}",
        "annual_tax_estimate": f"{slip.annual_tax_estimate:.2f}",
        "paye": f"{slip.paye:.2f}",
        "net": f"{slip.net:.2f}",
        "employer_contributions": f"{slip.employer_contributions:.2f}",
        "cost": f"{slip.cost:.2f}",
    }
