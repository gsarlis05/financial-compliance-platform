"""The monthly pay calculation (#297): pure, deterministic, ``Decimal`` throughout.

For one employee and one month, from the payroll rule set in force (``taxrules``):

- **Gross** = salary + overtime + bonus + 13th salary.
- **Bases.** Insurable earnings: salary, overtime and bonus up to the monthly ceiling; the 13th
  salary is insured as a period of its own, up to the monthly ceiling again, when the rule set says
  so (``thirteenth_own_ceiling``). GHS: gross, until the year's earnings reach the GHS annual cap.
  Total: gross, with no cap (Social Cohesion Fund).
- **Contributions** = base x rate, each rounded half up to the cent. The Holiday Fund is left out
  for an employee whose employer is exempted.
- **PAYE**, cumulative over the tax year: the year's taxable income is estimated as what was paid
  so far this year, plus this month, plus the remaining months at this month's regular salary,
  plus a 13th salary still to come. The tax on that estimate (the bands applied slice by slice)
  is spread in proportion to the taxable income paid; this month's PAYE is what is due to date
  less what was withheld before, never below zero. Taxable income is gross less the employee's
  contributions the rule set makes deductible (social insurance and GHS).
- **Net** = gross - the employee's contributions - PAYE.

The method and the rates are pending a professional's verification; nothing here is submitted.
"""

from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal

from fcp.modules.taxrules.api import PayrollRules

CENT = Decimal("0.01")
ZERO = Decimal(0)
MONTHS = 12


def cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, rounding=ROUND_HALF_UP)


@dataclass(frozen=True)
class Pay:
    """What is paid in the month."""

    salary: Decimal
    overtime: Decimal = ZERO
    bonus: Decimal = ZERO
    thirteenth: Decimal = ZERO

    @property
    def regular(self) -> Decimal:
        return self.salary + self.overtime + self.bonus

    @property
    def gross(self) -> Decimal:
        return self.regular + self.thirteenth


@dataclass(frozen=True)
class YearToDate:
    """The employee's earlier months of the same tax year."""

    taxable: Decimal = ZERO
    paye: Decimal = ZERO
    ghs_base: Decimal = ZERO
    thirteenth_paid: bool = False


@dataclass(frozen=True)
class Employment:
    monthly_salary: Decimal
    thirteenth_salary: bool
    holiday_fund_exempt: bool


@dataclass(frozen=True)
class Line:
    code: str  # SI, GHS, COHESION, REDUNDANCY, HRDF, HOLIDAY
    payer: str  # EMPLOYEE or EMPLOYER
    base: Decimal
    rate: Decimal
    amount: Decimal


@dataclass(frozen=True)
class Payslip:
    month: int  # 1 to 12
    pay: Pay
    lines: tuple[Line, ...]
    taxable: Decimal
    annual_taxable_estimate: Decimal
    annual_tax_estimate: Decimal
    paye: Decimal
    rules_id: str
    verified: bool
    year_to_date: YearToDate = field(default_factory=YearToDate)

    @property
    def gross(self) -> Decimal:
        return self.pay.gross

    def total(self, payer: str) -> Decimal:
        return sum((ln.amount for ln in self.lines if ln.payer == payer), ZERO)

    @property
    def employee_contributions(self) -> Decimal:
        return self.total("EMPLOYEE")

    @property
    def employer_contributions(self) -> Decimal:
        return self.total("EMPLOYER")

    @property
    def net(self) -> Decimal:
        return self.gross - self.employee_contributions - self.paye

    @property
    def cost(self) -> Decimal:
        """What the month costs the employer: gross plus the employer's contributions."""
        return self.gross + self.employer_contributions

    def after(self) -> YearToDate:
        """The year to date once this month is paid."""
        ghs = next((ln.base for ln in self.lines if ln.code == "GHS"), ZERO)
        return YearToDate(
            taxable=self.year_to_date.taxable + self.taxable,
            paye=self.year_to_date.paye + self.paye,
            ghs_base=self.year_to_date.ghs_base + ghs,
            thirteenth_paid=self.year_to_date.thirteenth_paid or self.pay.thirteenth > 0,
        )


def income_tax(rules: PayrollRules, income: Decimal) -> Decimal:
    """The year's income tax on ``income``, band by band (not rounded)."""
    tax, lower = ZERO, ZERO
    for band in rules.bands:
        upper = income if band.up_to is None else min(income, band.up_to)
        if upper > lower:
            tax += (upper - lower) * band.rate
        if band.up_to is None or income <= band.up_to:
            break
        lower = band.up_to
    return tax


def _bases(rules: PayrollRules, pay: Pay, ytd: YearToDate) -> dict[str, Decimal]:
    ceiling = rules.monthly_ceiling
    if rules.thirteenth_own_ceiling:
        insurable = min(pay.regular, ceiling) + min(pay.thirteenth, ceiling)
    else:
        insurable = min(pay.gross, ceiling)
    room = max(ZERO, rules.ghs_annual_cap - ytd.ghs_base)
    return {"INSURABLE": insurable, "GHS": min(pay.gross, room), "TOTAL": pay.gross}


def contributions(
    rules: PayrollRules, pay: Pay, ytd: YearToDate, holiday_fund_exempt: bool
) -> tuple[Line, ...]:
    bases = _bases(rules, pay, ytd)
    return tuple(
        Line(c.code, c.payer, bases[c.base], c.rate, cents(bases[c.base] * c.rate))
        for c in rules.contributions
        if not (c.unless_exempt and holiday_fund_exempt)
    )


def _taxable(rules: PayrollRules, pay: Pay, lines: tuple[Line, ...]) -> Decimal:
    deductible = sum(
        (ln.amount for ln in lines if ln.payer == "EMPLOYEE" and ln.code in rules.tax_deductible),
        ZERO,
    )
    return max(ZERO, pay.gross - deductible)


def payslip(
    rules: PayrollRules, employment: Employment, month: int, pay: Pay, ytd: YearToDate
) -> Payslip:
    """The month ``month`` (1 to 12) of the tax year, after ``ytd``."""
    if not 1 <= month <= MONTHS:
        raise ValueError("month must be 1 to 12")
    exempt = employment.holiday_fund_exempt
    lines = contributions(rules, pay, ytd, exempt)
    taxable = _taxable(rules, pay, lines)
    # The rest of the year at the regular salary, and a 13th salary still to be paid.
    regular = Pay(employment.monthly_salary)
    regular_taxable = _taxable(rules, regular, contributions(rules, regular, ytd, exempt))
    estimate = ytd.taxable + taxable + regular_taxable * (MONTHS - month)
    if employment.thirteenth_salary and not ytd.thirteenth_paid and pay.thirteenth == 0:
        extra = Pay(ZERO, thirteenth=employment.monthly_salary)
        estimate += _taxable(rules, extra, contributions(rules, extra, ytd, exempt))
    annual_tax = income_tax(rules, estimate)
    paid_so_far = ytd.taxable + taxable
    due = annual_tax * paid_so_far / estimate if estimate > 0 else ZERO
    paye = max(ZERO, cents(due) - ytd.paye)
    return Payslip(month, pay, lines, taxable, estimate, cents(annual_tax), paye, rules.id,
                   rules.verified, ytd)  # fmt: skip


def year_at_salary(
    rules: PayrollRules, employment: Employment, upto_month: int, first_month: int = 1
) -> YearToDate:
    """The year to date if every month from ``first_month`` before ``upto_month`` paid the
    regular salary (and nothing else): used to preview a month without earlier pay runs."""
    ytd = YearToDate()
    for month in range(first_month, upto_month):
        ytd = payslip(rules, employment, month, Pay(employment.monthly_salary), ytd).after()
    return ytd
