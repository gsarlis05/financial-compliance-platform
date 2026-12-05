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
- **Part months** (#304): an employee who joins or leaves during the month is paid the monthly
  salary for the calendar days employed: salary x days employed / days in the month, rounded
  half up to the cent. For a leaver, the PAYE estimate stops at the month of leaving.
- **13th salary** (#304): the monthly salary x the months worked in the year / 12, where a part
  month counts as its share of the month's calendar days. It is paid in December, or with a
  leaver's last month; the PAYE estimate expects it until it is paid.

- **Benefits in kind** (#305), valued by the employer or adviser, are taxable income but not cash:
  they are added to taxable income (and to the contribution bases the rule set names), never to
  gross or net pay.
- **Provident fund** (#305): the employee's and the employer's contributions are the basic salary
  (salary and 13th) x the rates in the employee's contract. The employee's is deducted from net
  pay and, with SI and GHS, from taxable income: the fund's share up to the rule set's cap on
  remuneration, and all deductible contributions up to its cap on income.
- **Personal deductions** (#305), the year's total as declared, lower the year's estimated taxable
  income before the tax on it is worked out.

The method and the rates are pending a professional's verification; nothing here is submitted.
"""

import calendar
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from fcp.modules.taxrules.api import PayrollRules

CENT = Decimal("0.01")
PROVIDENT = "PF"  # the provident fund's contribution code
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
    benefits: Decimal = ZERO  # benefits in kind: taxable, not paid in cash

    @property
    def basic(self) -> Decimal:
        """The basic salary a provident fund is worked out on."""
        return self.salary + self.thirteenth

    @property
    def income(self) -> Decimal:
        """Gross plus benefits in kind: the month's employment income."""
        return self.gross + self.benefits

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
    last_month: int = MONTHS  # the last month (1 to 12) employed in the tax year
    thirteenth: Decimal | None = None  # the year's 13th salary; None: the monthly salary
    provident_employee: Decimal = ZERO  # provident fund rates (fractions of the basic salary)
    provident_employer: Decimal = ZERO
    benefits: Decimal = ZERO  # monthly benefits in kind
    annual_deductions: Decimal = ZERO  # the year's personal deductions


@dataclass(frozen=True)
class Days:
    """The calendar days employed in a month, of the month's days."""

    employed: int
    of: int

    @property
    def full(self) -> bool:
        return self.employed == self.of


def days_employed(first: date, started_on: date, left_on: date | None) -> Days:
    """The calendar days of the month starting ``first`` from ``started_on`` to ``left_on``."""
    of = calendar.monthrange(first.year, first.month)[1]
    start = max(started_on, first)
    end = min(left_on, first.replace(day=of)) if left_on else first.replace(day=of)
    return Days(max(0, (end - start).days + 1), of)


def months_worked(year: int, started_on: date, left_on: date | None) -> Decimal:
    """The months employed in the year, a part month as its share of the calendar days."""
    total = Decimal(0)
    for month in range(1, MONTHS + 1):
        days = days_employed(date(year, month, 1), started_on, left_on)
        total += Decimal(days.employed) / Decimal(days.of)
    return total


def thirteenth_salary(monthly_salary: Decimal, months: Decimal) -> Decimal:
    """The 13th salary for ``months`` worked in the year: a full year earns a monthly salary."""
    if months == MONTHS:
        return monthly_salary
    return cents(monthly_salary * months / MONTHS)


def month_salary(monthly_salary: Decimal, days: Days) -> Decimal:
    """The salary for the days employed: the whole monthly salary for a full month."""
    if days.full:
        return monthly_salary
    return cents(monthly_salary * days.employed / days.of)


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
    annual_deductions: Decimal = ZERO  # the personal deductions taken off the year's estimate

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
    extra = {b: pay.benefits for b in rules.benefits_in_kind_bases}
    regular = pay.regular + extra.get("INSURABLE", ZERO)
    if rules.thirteenth_own_ceiling:
        insurable = min(regular, ceiling) + min(pay.thirteenth, ceiling)
    else:
        insurable = min(regular + pay.thirteenth, ceiling)
    room = max(ZERO, rules.ghs_annual_cap - ytd.ghs_base)
    ghs = min(pay.gross + extra.get("GHS", ZERO), room)
    return {"INSURABLE": insurable, "GHS": ghs, "TOTAL": pay.gross + extra.get("TOTAL", ZERO)}


def contributions(
    rules: PayrollRules, pay: Pay, ytd: YearToDate, holiday_fund_exempt: bool
) -> tuple[Line, ...]:
    bases = _bases(rules, pay, ytd)
    return tuple(
        Line(c.code, c.payer, bases[c.base], c.rate, cents(bases[c.base] * c.rate))
        for c in rules.contributions
        if not (c.unless_exempt and holiday_fund_exempt)
    )


def provident(employment: Employment, pay: Pay) -> tuple[Line, ...]:
    """The provident fund's contributions on the basic salary (#305), if the employee has one."""
    return tuple(
        Line(PROVIDENT, payer, pay.basic, rate, cents(pay.basic * rate))
        for payer, rate in (("EMPLOYEE", employment.provident_employee),
                            ("EMPLOYER", employment.provident_employer))
        if rate > 0
    )  # fmt: skip


def _lines(rules: PayrollRules, employment: Employment, pay: Pay, ytd: YearToDate) -> tuple[
    Line, ...]:  # fmt: skip
    return contributions(rules, pay, ytd, employment.holiday_fund_exempt) + provident(
        employment, pay)  # fmt: skip


def _taxable(rules: PayrollRules, pay: Pay, lines: tuple[Line, ...]) -> Decimal:
    """Income less the deductible contributions, within the rule set's caps."""
    mine = [ln for ln in lines if ln.payer == "EMPLOYEE"]
    deductible = sum((ln.amount for ln in mine if ln.code in rules.tax_deductible), ZERO)
    fund = sum((ln.amount for ln in mine if ln.code == PROVIDENT), ZERO)
    if rules.provident_fund_cap is not None:
        fund = min(fund, pay.income * rules.provident_fund_cap)
    deductible += fund
    if rules.deduction_cap is not None:
        deductible = min(deductible, pay.income * rules.deduction_cap)
    return max(ZERO, pay.income - deductible)


def payslip(
    rules: PayrollRules, employment: Employment, month: int, pay: Pay, ytd: YearToDate
) -> Payslip:
    """The month ``month`` (1 to 12) of the tax year, after ``ytd``."""
    if not 1 <= month <= MONTHS:
        raise ValueError("month must be 1 to 12")
    lines = _lines(rules, employment, pay, ytd)
    taxable = _taxable(rules, pay, lines)
    # The rest of the year employed at the regular salary, and a 13th salary still to be paid.
    regular = Pay(employment.monthly_salary, benefits=employment.benefits)
    regular_taxable = _taxable(rules, regular, _lines(rules, employment, regular, ytd))
    remaining = max(0, employment.last_month - month)
    estimate = ytd.taxable + taxable + regular_taxable * remaining
    if employment.thirteenth_salary and not ytd.thirteenth_paid and pay.thirteenth == 0:
        due = employment.monthly_salary if employment.thirteenth is None else employment.thirteenth
        extra = Pay(ZERO, thirteenth=due)
        estimate += _taxable(rules, extra, _lines(rules, employment, extra, ytd))
    deductions = min(employment.annual_deductions, estimate)
    annual_tax = income_tax(rules, estimate - deductions)
    paid_so_far = ytd.taxable + taxable
    due = annual_tax * paid_so_far / estimate if estimate > 0 else ZERO
    paye = max(ZERO, cents(due) - ytd.paye)
    return Payslip(month, pay, lines, taxable, estimate, cents(annual_tax), paye, rules.id,
                   rules.verified, ytd, deductions)  # fmt: skip


def year_at_salary(
    rules: PayrollRules, employment: Employment, upto_month: int, first_month: int = 1
) -> YearToDate:
    """The year to date if every month from ``first_month`` before ``upto_month`` paid the
    regular salary (and nothing else): used to preview a month without earlier pay runs."""
    ytd = YearToDate()
    for month in range(first_month, upto_month):
        pay = Pay(employment.monthly_salary, benefits=employment.benefits)
        ytd = payslip(rules, employment, month, pay, ytd).after()
    return ytd
