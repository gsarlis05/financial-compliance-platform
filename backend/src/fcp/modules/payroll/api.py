"""Public interface of the ``payroll`` module and its HTTP routes (#297).

Routes are entity-scoped. Amounts are decimal strings; rates are fractions (0.088 for 8.8%).
Every response that shows a calculation carries the payroll rule set used and whether a
professional has verified it.
"""

from datetime import date
from decimal import Decimal
from uuid import UUID

from django.http import HttpRequest
from django.utils import timezone
from ninja import Field, Query, Router, Schema, Status

from fcp.core import reviews
from fcp.core.api.permissions import requires
from fcp.modules.taxrules.api import PayrollRules
from fcp.modules.tenancy.api import workspace_ctx

from . import services
from .calc import Pay, Payslip, income_tax
from .models import Employee
from .services import EmployeeInput, money

__all__ = ["Pay", "Payslip", "income_tax", "router"]

router = Router(tags=["payroll"])
BASE = "/w/{slug}/entities/{uuid:entity_id}/payroll"
AMOUNT = r"^\d{1,9}(\.\d{1,2})?$"


class EmployeeIn(Schema):
    code: str = Field(min_length=1, max_length=20)
    name: str = Field(min_length=1, max_length=200)
    started_on: date
    left_on: date | None = None
    monthly_salary: str = Field(pattern=AMOUNT, description="Gross a month, e.g. 2500.00")
    social_insurance_no: str = Field(default="", max_length=20)
    tax_id: str = Field(default="", max_length=20, description="Tax Identification Code")
    thirteenth_salary: bool = Field(default=False, description="Paid a 13th salary")
    holiday_fund_exempt: bool = Field(
        default=False, description="The employer is exempted from the Holiday Fund for them"
    )


class EmployeeOut(Schema):
    id: UUID
    code: str
    name: str
    started_on: date
    left_on: date | None
    monthly_salary: str
    social_insurance_no: str
    tax_id: str
    thirteenth_salary: bool
    holiday_fund_exempt: bool


def _employee_out(e: Employee) -> EmployeeOut:
    return EmployeeOut(id=e.id, code=e.code, name=e.name, started_on=e.started_on,
                       left_on=e.left_on, monthly_salary=f"{e.monthly_salary:.2f}",
                       social_insurance_no=e.social_insurance_no, tax_id=e.tax_id,
                       thirteenth_salary=e.thirteenth_salary,
                       holiday_fund_exempt=e.holiday_fund_exempt)  # fmt: skip


def _input(p: EmployeeIn) -> EmployeeInput:
    return EmployeeInput(**p.dict())


class PayrollSourceOut(Schema):
    publisher: str
    title: str
    url: str
    note: str


class PayrollContributionOut(Schema):
    code: str
    payer: str
    rate: str
    base: str = Field(description="INSURABLE (up to the ceiling), GHS (up to its cap) or TOTAL")
    unless_exempt: bool


class PayrollBandOut(Schema):
    up_to: str | None
    rate: str


class PayrollRulesOut(Schema):
    id: str
    effective_from: date
    effective_to: date | None
    monthly_ceiling: str
    annual_ceiling: str
    ghs_annual_cap: str
    contributions: list[PayrollContributionOut]
    bands: list[PayrollBandOut]
    verified: bool
    review_status: str = Field(description="PENDING, OWNER_CHECKED or PROFESSIONALLY_VERIFIED")
    review_note: str
    verification_note: str
    sources: list[PayrollSourceOut]


SOURCE_FIELDS = ("publisher", "title", "url", "note")


def _rate(value: Decimal) -> str:
    return f"{value.normalize():f}"


def _rules_out(r: PayrollRules) -> PayrollRulesOut:
    review = (reviews.Review(r.id, "PROFESSIONALLY_VERIFIED", None, "", r.verification_note)
              if r.verified else reviews.review(reviews.payroll(r.jurisdiction)))  # fmt: skip
    return PayrollRulesOut(
        id=r.id, effective_from=r.effective_from, effective_to=r.effective_to,
        monthly_ceiling=f"{r.monthly_ceiling:.2f}", annual_ceiling=f"{r.annual_ceiling:.2f}",
        ghs_annual_cap=f"{r.ghs_annual_cap:.2f}",
        contributions=[PayrollContributionOut(code=c.code, payer=c.payer, rate=_rate(c.rate),
                                              base=c.base, unless_exempt=c.unless_exempt)
                       for c in r.contributions],
        bands=[PayrollBandOut(up_to=None if b.up_to is None else f"{b.up_to:.2f}",
                              rate=_rate(b.rate)) for b in r.bands],
        verified=r.verified, review_status=review.status, review_note=review.label(),
        verification_note=r.verification_note,
        sources=[PayrollSourceOut(**{k: s.get(k, "") for k in SOURCE_FIELDS})
                 for s in r.sources],
    )  # fmt: skip


class PayLineOut(Schema):
    code: str
    payer: str
    base: str
    rate: str
    amount: str


class PayslipOut(Schema):
    employee_id: UUID
    month: date
    salary: str
    overtime: str
    bonus: str
    thirteenth: str
    gross: str
    lines: list[PayLineOut]
    employee_contributions: str
    employer_contributions: str
    taxable: str
    annual_taxable_estimate: str
    annual_tax_estimate: str
    paye: str
    net: str
    cost: str = Field(description="Gross plus the employer's contributions")
    rules: PayrollRulesOut
    assumption: str = Field(description="What the calculation assumed about earlier months")


class PayMonthQuery(Schema):
    month: date = Field(description="Any day of the month")
    overtime: str = Field(default="0", pattern=AMOUNT)
    bonus: str = Field(default="0", pattern=AMOUNT)
    thirteenth: str = Field(default="0", pattern=AMOUNT, description="13th salary paid")
    salary: str | None = Field(
        default=None, pattern=AMOUNT, description="Instead of the monthly salary (a part month)"
    )


@router.get(f"{BASE}/employees", response=list[EmployeeOut])
@requires("payroll.read")
def list_employees(request: HttpRequest, slug: str, entity_id: UUID) -> list[EmployeeOut]:
    ctx = workspace_ctx(request, slug, entity_id)
    return [_employee_out(e) for e in services.employees(ctx, entity_id)]


@router.post(f"{BASE}/employees", response={201: EmployeeOut})
@requires("payroll.manage")
def add_employee(
    request: HttpRequest, slug: str, entity_id: UUID, payload: EmployeeIn
) -> Status[EmployeeOut]:
    ctx = workspace_ctx(request, slug, entity_id)
    return Status(201, _employee_out(services.add_employee(ctx, entity_id, _input(payload))))


@router.get(f"{BASE}/employees/{{uuid:employee_id}}", response=EmployeeOut)
@requires("payroll.read")
def get_employee(
    request: HttpRequest, slug: str, entity_id: UUID, employee_id: UUID
) -> EmployeeOut:
    ctx = workspace_ctx(request, slug, entity_id)
    return _employee_out(services.employee(ctx, entity_id, employee_id))


@router.put(f"{BASE}/employees/{{uuid:employee_id}}", response=EmployeeOut)
@requires("payroll.manage")
def correct_employee(
    request: HttpRequest, slug: str, entity_id: UUID, employee_id: UUID, payload: EmployeeIn
) -> EmployeeOut:
    ctx = workspace_ctx(request, slug, entity_id)
    return _employee_out(services.correct_employee(ctx, entity_id, employee_id, _input(payload)))


@router.get(f"{BASE}/employees/{{uuid:employee_id}}/month", response=PayslipOut)
@requires("payroll.read")
def month_preview(
    request: HttpRequest, slug: str, entity_id: UUID, employee_id: UUID, q: Query[PayMonthQuery]
) -> PayslipOut:
    """One month's pay of one employee: contributions, PAYE and net. Earlier months of the year
    are assumed paid at the regular salary until pay runs exist. Nothing is saved."""
    ctx = workspace_ctx(request, slug, entity_id)
    e = services.employee(ctx, entity_id, employee_id)
    salary = money(q.salary, "salary") if q.salary is not None else e.monthly_salary
    pay = Pay(salary, money(q.overtime, "overtime"), money(q.bonus, "bonus"),
              money(q.thirteenth, "thirteenth"))  # fmt: skip
    slip = services.month_preview(ctx, entity_id, employee_id, q.month, pay)
    rules = services.rules_for_month(ctx, entity_id, q.month)
    return PayslipOut(
        employee_id=e.id, month=q.month.replace(day=1), salary=f"{pay.salary:.2f}",
        overtime=f"{pay.overtime:.2f}", bonus=f"{pay.bonus:.2f}",
        thirteenth=f"{pay.thirteenth:.2f}", gross=f"{slip.gross:.2f}",
        lines=[PayLineOut(code=ln.code, payer=ln.payer, base=f"{ln.base:.2f}", rate=_rate(ln.rate),
                       amount=f"{ln.amount:.2f}") for ln in slip.lines],
        employee_contributions=f"{slip.employee_contributions:.2f}",
        employer_contributions=f"{slip.employer_contributions:.2f}",
        taxable=f"{slip.taxable:.2f}",
        annual_taxable_estimate=f"{slip.annual_taxable_estimate:.2f}",
        annual_tax_estimate=f"{slip.annual_tax_estimate:.2f}", paye=f"{slip.paye:.2f}",
        net=f"{slip.net:.2f}", cost=f"{slip.cost:.2f}", rules=_rules_out(rules),
        assumption="Earlier months of the year are assumed paid at the regular salary.",
    )  # fmt: skip


class PayrollRulesQuery(Schema):
    day: date | None = Field(default=None, description="Default: today")


@router.get(f"{BASE}/rules", response=PayrollRulesOut)
@requires("payroll.read")
def payroll_rules(
    request: HttpRequest, slug: str, entity_id: UUID, q: Query[PayrollRulesQuery]
) -> PayrollRulesOut:
    """The payroll rule set in force on a day, with its sources and review status."""
    ctx = workspace_ctx(request, slug, entity_id)
    return _rules_out(services.rules_for_month(ctx, entity_id, q.day or timezone.localdate()))
