"""Public interface of the ``payroll`` module and its HTTP routes (#297).

Routes are entity-scoped. Amounts are decimal strings; rates are fractions (0.088 for 8.8%).
Every response that shows a calculation carries the payroll rule set used and whether a
professional has verified it.
"""

from calendar import monthrange
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from django.http import HttpRequest, HttpResponse
from django.utils import timezone
from ninja import Field, Query, Router, Schema, Status

from fcp.core import reviews
from fcp.core.api.permissions import requires
from fcp.core.export import book as export_book
from fcp.core.export.book import Lang
from fcp.modules.audit_log.api import record as audit
from fcp.modules.ledger.api import BookOut, book_out
from fcp.modules.rules.api import RuleRevisionOut, revision_out
from fcp.modules.taxrules.api import PayrollRules
from fcp.modules.tenancy.api import WorkspaceContext, workspace_ctx

from . import delivery, payslips, reports, revisions, runs, services, yearend
from .calc import Pay, Payslip, days_employed, income_tax, month_salary
from .models import Employee, PayRunLine
from .runs import LineRequest, RunPreview, RunView
from .services import EmployeeInput, money

__all__ = ["Pay", "Payslip", "income_tax", "router"]

router = Router(tags=["payroll"])
BASE = "/w/{slug}/entities/{uuid:entity_id}/payroll"
RATE = r"^0(\.\d{1,4})?$"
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
    provident_employee_rate: str = Field(
        default="0", pattern=RATE, description="Provident fund, employee: e.g. 0.05 for 5%"
    )
    provident_employer_rate: str = Field(
        default="0", pattern=RATE, description="Provident fund, employer: e.g. 0.05 for 5%"
    )
    benefits_in_kind: str = Field(
        default="0.00", pattern=AMOUNT, description="Benefits in kind a month, as valued"
    )
    iban: str = Field(default="", max_length=42, description="Where net pay goes (SEPA file)")
    email: str = Field(default="", max_length=254, description="Where payslips are e-mailed")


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
    provident_employee_rate: str
    provident_employer_rate: str
    benefits_in_kind: str
    iban: str
    email: str


def _employee_out(e: Employee) -> EmployeeOut:
    return EmployeeOut(id=e.id, code=e.code, name=e.name, started_on=e.started_on,
                       left_on=e.left_on, monthly_salary=f"{e.monthly_salary:.2f}",
                       social_insurance_no=e.social_insurance_no, tax_id=e.tax_id,
                       thirteenth_salary=e.thirteenth_salary,
                       holiday_fund_exempt=e.holiday_fund_exempt,
                       provident_employee_rate=str(e.provident_employee_rate.normalize()),
                       provident_employer_rate=str(e.provident_employer_rate.normalize()),
                       benefits_in_kind=f"{e.benefits_in_kind:.2f}", iban=e.iban,
                       email=e.email)  # fmt: skip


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
    annual_deductions: str = Field(default="0.00", description="Personal deductions of the year")
    paye: str
    net: str
    cost: str = Field(description="Gross plus the employer's contributions")
    rules: PayrollRulesOut
    assumption: str = Field(description="What the calculation assumed about earlier months")
    assumed_months: list[int] = Field(description="Earlier months without a pay run (1 to 12)")
    days: int | None = Field(default=None, description="Calendar days employed in a part month")
    month_days: int = Field(default=0, description="The month's calendar days")
    benefits: str = Field(default="0.00", description="Benefits in kind: taxable, not cash")


def _assumption(months: list[int]) -> str:
    if not months:
        return "The year to date is taken from the pay runs."
    listed = ", ".join(f"{m:02d}" for m in months)
    return f"Months without a pay run ({listed}) are assumed paid at the regular salary."


class PayMonthQuery(Schema):
    month: date = Field(description="Any day of the month")
    overtime: str = Field(default="0", pattern=AMOUNT)
    bonus: str = Field(default="0", pattern=AMOUNT)
    thirteenth: str = Field(default="0", pattern=AMOUNT, description="13th salary paid")
    benefits: str | None = Field(
        default=None, pattern=AMOUNT, description="Benefits in kind; default: the employee's"
    )
    salary: str | None = Field(
        default=None,
        pattern=AMOUNT,
        description="Instead of the salary for the days employed (default: the monthly salary, "
        "or its share of the calendar days in a part month)",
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


# --- personal deductions (#305) ---------------------------------------------------------------

DEDUCTION_KINDS = r"^(CHILDREN|HOUSING_INTEREST|RENT|GREEN|HOME_INSURANCE|OTHER)$"


class DeductionIn(Schema):
    kind: str = Field(pattern=DEDUCTION_KINDS)
    amount: str = Field(pattern=AMOUNT, description="The year's amount, e.g. 1000.00")
    note: str = Field(default="", max_length=200)


class DeductionsIn(Schema):
    items: list[DeductionIn] = Field(max_length=6)


class DeductionOut(Schema):
    kind: str
    amount: str
    note: str


class DeductionsOut(Schema):
    year: int
    items: list[DeductionOut]
    total: str


class YearQuery(Schema):
    year: int = Field(ge=2000, le=2100)


def _deductions_out(year: int, found: list[Any]) -> DeductionsOut:
    total = sum((d.amount for d in found), Decimal(0))
    return DeductionsOut(year=year, items=[DeductionOut(kind=d.kind, amount=_m(d.amount),
                                                        note=d.note) for d in found],
                         total=_m(total))  # fmt: skip


@router.get(f"{BASE}/employees/{{uuid:employee_id}}/deductions", response=DeductionsOut)
@requires("payroll.read")
def employee_deductions(
    request: HttpRequest, slug: str, entity_id: UUID, employee_id: UUID, q: Query[YearQuery]
) -> DeductionsOut:
    """The employee's personal tax deductions for a year, as declared: they lower the income PAYE
    is worked out on in the pay runs prepared afterwards."""
    ctx = workspace_ctx(request, slug, entity_id)
    return _deductions_out(q.year, services.deductions(ctx, entity_id, employee_id, q.year))


@router.put(f"{BASE}/employees/{{uuid:employee_id}}/deductions", response=DeductionsOut)
@requires("payroll.manage")
def set_employee_deductions(
    request: HttpRequest, slug: str, entity_id: UUID, employee_id: UUID, q: Query[YearQuery],
    payload: DeductionsIn,
) -> DeductionsOut:  # fmt: skip
    """Replace the employee's personal deductions for the year; audited. Eligibility and limits
    are for the employer or adviser to check: they are not worked out here."""
    ctx = workspace_ctx(request, slug, entity_id)
    items = [(i.kind, i.amount, i.note) for i in payload.items]
    found = services.set_deductions(ctx, entity_id, employee_id, q.year, items)
    return _deductions_out(q.year, found)


@router.get(f"{BASE}/employees/{{uuid:employee_id}}/month", response=PayslipOut)
@requires("payroll.read")
def month_preview(
    request: HttpRequest, slug: str, entity_id: UUID, employee_id: UUID, q: Query[PayMonthQuery]
) -> PayslipOut:
    """One month's pay of one employee: contributions, PAYE and net, after the year's pay runs
    (a month without a pay run is assumed paid at the regular salary). Nothing is saved."""
    ctx = workspace_ctx(request, slug, entity_id)
    e = services.employee(ctx, entity_id, employee_id)
    days = days_employed(q.month.replace(day=1), e.started_on, e.left_on)
    salary = (money(q.salary, "salary") if q.salary is not None
              else month_salary(e.monthly_salary, days))  # fmt: skip
    benefits = (money(q.benefits, "benefits") if q.benefits is not None
                else month_salary(e.benefits_in_kind, days))  # fmt: skip
    pay = Pay(salary, money(q.overtime, "overtime"), money(q.bonus, "bonus"),
              money(q.thirteenth, "thirteenth"), benefits)  # fmt: skip
    slip, assumed = runs.employee_month(ctx, entity_id, employee_id, q.month, pay)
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
        assumption=_assumption(assumed), assumed_months=assumed,
        days=None if days.full else days.employed, month_days=days.of,
        benefits=f"{pay.benefits:.2f}", annual_deductions=f"{slip.annual_deductions:.2f}",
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


# --- pay runs (#298) ----------------------------------------------------------------------------


class PayRunLineIn(Schema):
    employee_id: UUID
    salary: str | None = Field(default=None, pattern=AMOUNT, description="Default: monthly salary")
    overtime: str = Field(default="0", pattern=AMOUNT)
    bonus: str = Field(default="0", pattern=AMOUNT)
    thirteenth: str | None = Field(
        default=None, pattern=AMOUNT, description="Default: the monthly salary in December"
    )
    benefits: str | None = Field(
        default=None, pattern=AMOUNT, description="Benefits in kind; default: the employee's"
    )


class PayRunIn(Schema):
    month: date = Field(description="Any day of the month")
    pay_date: date | None = Field(default=None, description="Default: the month's last day")
    lines: list[PayRunLineIn] | None = Field(
        default=None, description="Default: every employee employed in the month"
    )


class PayCodeTotalOut(Schema):
    code: str
    employee: str
    employer: str
    total: str


class PayRunPostingOut(Schema):
    account_code: str
    account_name: str
    debit: str
    credit: str
    memo: str
    reference: str


class PayRunLineOut(Schema):
    employee_id: UUID
    employee_code: str
    employee_name: str
    salary: str
    overtime: str
    bonus: str
    thirteenth: str
    gross: str
    contributions: list[PayLineOut]
    employee_contributions: str
    employer_contributions: str
    taxable: str
    paye: str
    net: str
    cost: str
    assumed_months: list[int] = Field(description="Earlier months assumed paid at the salary")
    days: int | None = Field(default=None, description="Calendar days employed in a part month")
    month_days: int = Field(default=0, description="The month's calendar days")
    benefits: str = Field(default="0.00", description="Benefits in kind: taxable, not cash")
    net_paid: bool = Field(default=False, description="A live net-pay payment covers it")


class PayRunTotals(Schema):
    gross: str
    employee_contributions: str
    employer_contributions: str
    paye: str
    net: str
    cost: str
    by_code: list[PayCodeTotalOut]


class PayRunPreviewOut(Schema):
    month: date
    pay_date: date
    lines: list[PayRunLineOut]
    totals: PayRunTotals
    postings: list[PayRunPostingOut]
    rules: PayrollRulesOut


class PayRunPaymentOut(Schema):
    id: UUID
    kind: str
    bank_account_id: UUID
    paid_on: date
    amount: str
    entry_id: UUID
    entry_status: str
    entry_ref: str
    live: bool
    employee_id: UUID | None = Field(default=None, description="Net pay of this employee alone")
    covers: list[UUID] = Field(default=[], description="Net pay: the employees it pays")


class PayRunOut(Schema):
    id: UUID
    month: date
    pay_date: date
    rules_id: str
    rules_verified: bool
    entry_id: UUID
    entry_status: str = Field(description="DRAFT ... POSTED, VOID, REJECTED, REVERSED or MISSING")
    entry_ref: str
    live: bool = Field(description="False once cancelled or its entry ended")
    employees: int
    totals: PayRunTotals
    lines: list[PayRunLineOut]
    payments: list[PayRunPaymentOut]
    revised_since: list[RuleRevisionOut] = Field(
        description="Payroll rules recorded after the run was prepared that cover its month "
        "(M9-5); the run's figures never change"
    )


def _m(value: Decimal) -> str:
    return f"{value:.2f}"


def _totals(gross: Decimal, ee: Decimal, er: Decimal, paye: Decimal, net: Decimal,
            codes: list[runs.CodeTotal]) -> PayRunTotals:  # fmt: skip
    by_code = [PayCodeTotalOut(code=t.code, employee=_m(t.employee), employer=_m(t.employer),
                               total=_m(t.total)) for t in codes]  # fmt: skip
    return PayRunTotals(gross=_m(gross), employee_contributions=_m(ee),
                        employer_contributions=_m(er), paye=_m(paye), net=_m(net),
                        cost=_m(gross + er), by_code=by_code)  # fmt: skip


def _preview_out(p: RunPreview) -> PayRunPreviewOut:
    return PayRunPreviewOut(
        month=p.month, pay_date=p.pay_date,
        lines=[PayRunLineOut(
            employee_id=ln.employee.id, employee_code=ln.employee.code,
            employee_name=ln.employee.name, salary=_m(ln.slip.pay.salary),
            overtime=_m(ln.slip.pay.overtime), bonus=_m(ln.slip.pay.bonus),
            thirteenth=_m(ln.slip.pay.thirteenth), gross=_m(ln.slip.gross),
            contributions=[PayLineOut(code=c.code, payer=c.payer, base=_m(c.base),
                                      rate=_rate(c.rate), amount=_m(c.amount))
                           for c in ln.slip.lines],
            employee_contributions=_m(ln.slip.employee_contributions),
            employer_contributions=_m(ln.slip.employer_contributions),
            taxable=_m(ln.slip.taxable), paye=_m(ln.slip.paye), net=_m(ln.slip.net),
            cost=_m(ln.slip.cost), assumed_months=ln.assumed_months,
            days=ln.days.employed if ln.days else None,
            month_days=monthrange(p.month.year, p.month.month)[1],
            benefits=_m(ln.slip.pay.benefits),
        ) for ln in p.lines],
        totals=_totals(p.gross, p.employee_contributions, p.employer_contributions, p.paye, p.net,
                       p.by_code),
        postings=[PayRunPostingOut(account_code=x.account.code, account_name=x.account.name,
                             debit=_m(x.debit), credit=_m(x.credit), memo=x.memo,
                             reference=x.reference) for x in p.postings],
        rules=_rules_out(p.rules),
    )  # fmt: skip


def _line_out(ln: PayRunLine, paid: frozenset[UUID] = frozenset()) -> PayRunLineOut:
    return PayRunLineOut(
        employee_id=ln.employee_id, employee_code=ln.employee.code,
        employee_name=ln.employee.name, salary=_m(ln.salary), overtime=_m(ln.overtime),
        bonus=_m(ln.bonus), thirteenth=_m(ln.thirteenth), gross=_m(ln.gross),
        contributions=[PayLineOut(code=c["code"], payer=c["payer"], base=c["base"],
                                  rate=_rate(Decimal(c["rate"])), amount=c["amount"])
                       for c in ln.contributions],
        employee_contributions=_m(ln.employee_contributions),
        employer_contributions=_m(ln.employer_contributions), taxable=_m(ln.taxable),
        paye=_m(ln.paye), net=_m(ln.net), cost=_m(ln.gross + ln.employer_contributions),
        assumed_months=[], days=ln.days,
        month_days=monthrange(ln.run.month.year, ln.run.month.month)[1],
        net_paid=ln.employee_id in paid, benefits=_m(ln.benefits),
    )  # fmt: skip


def _run_out(v: RunView) -> PayRunOut:
    r = v.run
    return PayRunOut(
        id=r.id, month=r.month, pay_date=r.pay_date, rules_id=r.rules.get("id", ""),
        rules_verified=bool(r.rules.get("verified")), entry_id=r.entry_id,
        entry_status=v.entry_status, entry_ref=v.entry_ref, live=v.live, employees=len(v.lines),
        totals=_totals(r.gross, r.employee_contributions, r.employer_contributions, r.paye, r.net,
                       v.by_code),
        lines=[_line_out(ln, v.net_paid) for ln in v.lines],
        payments=[PayRunPaymentOut(id=p.payment.id, kind=p.payment.kind,
                             bank_account_id=p.payment.bank_account_id, paid_on=p.payment.paid_on,
                             amount=_m(p.payment.amount), entry_id=p.payment.entry_id,
                             entry_status=p.entry_status, entry_ref=p.entry_ref, live=p.live,
                             employee_id=p.payment.employee_id, covers=sorted(p.covers))
                  for p in v.payments],
        revised_since=[revision_out(f) for f in revisions.for_run(v)],
    )  # fmt: skip


def _requests(payload: PayRunIn) -> list[LineRequest] | None:
    if payload.lines is None:
        return None
    return [LineRequest(
        employee_id=ln.employee_id,
        salary=None if ln.salary is None else money(ln.salary, "salary"),
        overtime=money(ln.overtime, "overtime"), bonus=money(ln.bonus, "bonus"),
        thirteenth=None if ln.thirteenth is None else money(ln.thirteenth, "thirteenth"),
        benefits=None if ln.benefits is None else money(ln.benefits, "benefits"),
    ) for ln in payload.lines]  # fmt: skip


@router.get(f"{BASE}/runs", response=list[PayRunOut])
@requires("payroll.read")
def list_runs(request: HttpRequest, slug: str, entity_id: UUID) -> list[PayRunOut]:
    """The entity's pay runs, newest first, with the status of their entries and payments."""
    ctx = workspace_ctx(request, slug, entity_id)
    return [_run_out(v) for v in runs.runs(ctx, entity_id)]


@router.post(f"{BASE}/runs/preview", response=PayRunPreviewOut)
@requires("payroll.read")
def preview_run(
    request: HttpRequest, slug: str, entity_id: UUID, payload: PayRunIn
) -> PayRunPreviewOut:
    """The month's pay run and its journal entry as they would be prepared. Nothing is saved."""
    ctx = workspace_ctx(request, slug, entity_id)
    return _preview_out(runs.preview_run(ctx, entity_id, payload.month, pay_date=payload.pay_date,
                                         lines=_requests(payload)))  # fmt: skip


@router.post(f"{BASE}/runs", response={201: PayRunOut})
@requires("payroll.manage")
def prepare_run(
    request: HttpRequest, slug: str, entity_id: UUID, payload: PayRunIn
) -> Status[PayRunOut]:
    """Prepare the month's pay run as a draft journal entry (it is approved and posted as usual)."""
    ctx = workspace_ctx(request, slug, entity_id)
    view = runs.prepare_run(ctx, entity_id, payload.month, pay_date=payload.pay_date,
                            lines=_requests(payload))  # fmt: skip
    return Status(201, _run_out(view))


@router.get(f"{BASE}/runs/{{uuid:run_id}}", response=PayRunOut)
@requires("payroll.read")
def get_run(request: HttpRequest, slug: str, entity_id: UUID, run_id: UUID) -> PayRunOut:
    ctx = workspace_ctx(request, slug, entity_id)
    return _run_out(runs.run(ctx, entity_id, run_id))


class PayRunPaymentIn(Schema):
    kind: str = Field(pattern=r"^(NET|CONTRIBUTIONS|PROVIDENT|PAYE)$")
    bank_account_id: UUID
    paid_on: date
    employee_id: UUID | None = Field(
        default=None,
        description="Net pay of one employee (e.g. a leaver); default: everyone's "
        "net pay not yet paid",
    )


@router.post(f"{BASE}/runs/{{uuid:run_id}}/payments", response={201: PayRunOut})
@requires("payroll.manage")
def prepare_payment(
    request: HttpRequest, slug: str, entity_id: UUID, run_id: UUID, payload: PayRunPaymentIn
) -> Status[PayRunOut]:
    """Prepare the payment of a posted run's net pay (everyone's not yet paid, or one employee's),
    contributions or PAYE from a bank account, as a draft journal entry."""
    ctx = workspace_ctx(request, slug, entity_id)
    view = runs.prepare_payment(ctx, entity_id, run_id, kind=payload.kind,
                                bank_account_id=payload.bank_account_id,
                                paid_on=payload.paid_on,
                                employee_id=payload.employee_id)  # fmt: skip
    return Status(201, _run_out(view))


# --- payslips, employee ledger and the monthly return figures (#299) ---------------------------

EXPORT_TYPES = {
    "pdf": "application/pdf",
    "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    "csv": "text/csv; charset=utf-8",
}


def _file(content: str | bytes, fmt: str, filename: str) -> HttpResponse:
    response = HttpResponse(content, content_type=EXPORT_TYPES[fmt])
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


def _exported(ctx: WorkspaceContext, entity_id: UUID, what: str, filename: str,
              **changes: object) -> None:  # fmt: skip
    audit(tenant_id=ctx.tenant.id, actor_user_id=ctx.user.id, action="payroll.exported",
          subject_type="report", subject_id=what, entity_id=entity_id,
          changes={"filename": filename, **{k: str(v) for k, v in changes.items()}})  # fmt: skip


def _render(book: export_book.Book, fmt: str, lang: Lang) -> str | bytes:
    generated = timezone.localtime()
    if fmt == "csv":
        return export_book.to_csv(book, lang)
    if fmt == "xlsx":
        return export_book.to_xlsx(book, lang, generated=generated)
    return export_book.to_pdf(book, lang, generated=generated)


class PayslipQuery(Schema):
    employee_id: UUID | None = Field(default=None, description="One employee; default: all")
    lang: Lang = "en"


@router.get(f"{BASE}/runs/{{uuid:run_id}}/payslips")
@requires("payroll.read")
def run_payslips(
    request: HttpRequest, slug: str, entity_id: UUID, run_id: UUID, q: Query[PayslipQuery]
) -> HttpResponse:
    """The payslips of a pay run (one page each) or of one employee, as a PDF; audited."""
    ctx = workspace_ctx(request, slug, entity_id)
    pdf, filename = payslips.payslips_pdf(ctx, entity_id, run_id, employee_id=q.employee_id,
                                          lang=q.lang, generated=timezone.localtime())  # fmt: skip
    _exported(ctx, entity_id, "payslips", filename, run=run_id, employee=q.employee_id or "all")
    return _file(pdf, "pdf", filename)


class EmployeeLedgerQuery(Schema):
    date_from: date
    date_to: date
    subject_id: UUID | None = Field(default=None, description="One employee; default: all")
    lang: Lang = "en"


class EmployeeLedgerExportQuery(EmployeeLedgerQuery):
    format: Literal["pdf", "xlsx", "csv"] = "pdf"


def _ledger_book(ctx: WorkspaceContext, entity_id: UUID, q: EmployeeLedgerQuery) -> Any:
    return reports.employee_ledger(ctx, entity_id, date_from=q.date_from, date_to=q.date_to,
                                   employee_id=q.subject_id, lang=q.lang)  # fmt: skip


@router.get(f"{BASE}/ledger", response=BookOut)
@requires("payroll.read")
def employee_ledger(
    request: HttpRequest, slug: str, entity_id: UUID, q: Query[EmployeeLedgerQuery]
) -> BookOut:
    """The employee ledger for a period: net pay owed by posted pay runs and paid by posted
    net-pay payments, with each employee's balance still owed."""
    ctx = workspace_ctx(request, slug, entity_id)
    return book_out(_ledger_book(ctx, entity_id, q))


@router.get(f"{BASE}/ledger/export")
@requires("payroll.read")
def export_employee_ledger(
    request: HttpRequest, slug: str, entity_id: UUID, q: Query[EmployeeLedgerExportQuery]
) -> HttpResponse:
    """The employee ledger as a PDF to print, XLSX or CSV; audited."""
    ctx = workspace_ctx(request, slug, entity_id)
    book = _ledger_book(ctx, entity_id, q)
    filename = f"employee-ledger-{q.date_from.isoformat()}-{q.date_to.isoformat()}.{q.format}"
    _exported(ctx, entity_id, "employee_ledger", filename, subject=q.subject_id or "all")
    return _file(_render(book, q.format, q.lang), q.format, filename)


class FiguresQuery(Schema):
    month: date = Field(description="Any day of the month")
    lang: Lang = "en"


class FiguresExportQuery(FiguresQuery):
    format: Literal["pdf", "xlsx", "csv"] = "pdf"


@router.get(f"{BASE}/figures", response=BookOut)
@requires("payroll.read")
def monthly_figures(
    request: HttpRequest, slug: str, entity_id: UUID, q: Query[FiguresQuery]
) -> BookOut:
    """The month's figures for the Social Insurance and income tax returns, from its pay run.
    Shown and exported only: nothing is submitted."""
    ctx = workspace_ctx(request, slug, entity_id)
    return book_out(reports.monthly_figures(ctx, entity_id, q.month, q.lang))


@router.get(f"{BASE}/figures/export")
@requires("payroll.read")
def export_monthly_figures(
    request: HttpRequest, slug: str, entity_id: UUID, q: Query[FiguresExportQuery]
) -> HttpResponse:
    """The month's return figures as a PDF, XLSX or CSV; audited. Nothing is submitted."""
    ctx = workspace_ctx(request, slug, entity_id)
    book = reports.monthly_figures(ctx, entity_id, q.month, q.lang)
    filename = f"payroll-figures-{q.month:%Y-%m}.{q.format}"
    _exported(ctx, entity_id, "payroll_figures", filename, month=f"{q.month:%Y-%m}")
    return _file(_render(book, q.format, q.lang), q.format, filename)


# --- year end: the annual figures and certificates (#303) -------------------------------------


class AnnualQuery(Schema):
    year: int = Field(ge=2000, le=2100)
    lang: Lang = "en"


class AnnualExportQuery(AnnualQuery):
    format: Literal["pdf", "xlsx", "csv"] = "pdf"


class CertificatesQuery(AnnualQuery):
    employee_id: UUID | None = Field(default=None, description="One employee; default: all")


@router.get(f"{BASE}/annual", response=BookOut)
@requires("payroll.read")
def annual_figures(
    request: HttpRequest, slug: str, entity_id: UUID, q: Query[AnnualQuery]
) -> BookOut:
    """The year's payroll figures per employee and per month, for the employer's annual return
    (TD7). Shown and exported only: nothing is submitted."""
    ctx = workspace_ctx(request, slug, entity_id)
    return book_out(yearend.annual_figures(ctx, entity_id, q.year, q.lang))


@router.get(f"{BASE}/annual/export")
@requires("payroll.read")
def export_annual_figures(
    request: HttpRequest, slug: str, entity_id: UUID, q: Query[AnnualExportQuery]
) -> HttpResponse:
    """The year's payroll figures as a PDF, XLSX or CSV; audited. Nothing is submitted."""
    ctx = workspace_ctx(request, slug, entity_id)
    book = yearend.annual_figures(ctx, entity_id, q.year, q.lang)
    filename = f"payroll-annual-{q.year}.{q.format}"
    _exported(ctx, entity_id, "payroll_annual", filename, year=q.year)
    return _file(_render(book, q.format, q.lang), q.format, filename)


@router.get(f"{BASE}/certificates")
@requires("payroll.read")
def annual_certificates(
    request: HttpRequest, slug: str, entity_id: UUID, q: Query[CertificatesQuery]
) -> HttpResponse:
    """The employees' annual certificates (TD63 figures; one page each) or one employee's, as a
    PDF; audited. Not the official form; nothing is submitted."""
    ctx = workspace_ctx(request, slug, entity_id)
    pdf, filename = yearend.certificates_pdf(
        ctx, entity_id, q.year, employee_id=q.employee_id, lang=q.lang,
        generated=timezone.localtime(),
    )  # fmt: skip
    _exported(ctx, entity_id, "payroll_certificates", filename, year=q.year,
              employee=q.employee_id or "all")  # fmt: skip
    return _file(pdf, "pdf", filename)


# --- the SEPA file of net pay and payslips by e-mail (#306) ---------------------------------------


@router.get(f"{BASE}/runs/{{uuid:run_id}}/payments/{{uuid:payment_id}}/sepa")
@requires("payroll.manage")
def net_pay_sepa_file(
    request: HttpRequest, slug: str, entity_id: UUID, run_id: UUID, payment_id: UUID
) -> HttpResponse:
    """A live net-pay payment as a SEPA credit transfer file (pain.001.001.03) to upload to the
    bank; audited. The app initiates no payment."""
    ctx = workspace_ctx(request, slug, entity_id)
    xml, filename = delivery.sepa_file(ctx, entity_id, run_id, payment_id)
    response = HttpResponse(xml, content_type="application/xml; charset=utf-8")
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    return response


class PayslipEmailOut(Schema):
    employee_id: UUID
    address: str
    status: str = Field(description="SENT or FAILED")
    error: str
    sent_at: datetime


class RecipientOut(Schema):
    employee_id: UUID
    employee_code: str
    employee_name: str
    email: str = Field(description="The employee's address; empty: cannot be e-mailed")
    last: PayslipEmailOut | None = Field(description="The latest payslip e-mail of this run")


def _email_out(e: Any) -> PayslipEmailOut:
    return PayslipEmailOut(employee_id=e.employee_id, address=e.address, status=e.status,
                           error=e.error, sent_at=e.created_at)  # fmt: skip


@router.get(f"{BASE}/runs/{{uuid:run_id}}/payslip-emails", response=list[RecipientOut])
@requires("payroll.manage")
def payslip_recipients(
    request: HttpRequest, slug: str, entity_id: UUID, run_id: UUID
) -> list[RecipientOut]:
    """Who in the run can be e-mailed a payslip, and the latest e-mail sent to each."""
    ctx = workspace_ctx(request, slug, entity_id)
    return [RecipientOut(employee_id=r.employee.id, employee_code=r.employee.code,
                         employee_name=r.employee.name, email=r.employee.email,
                         last=_email_out(r.last) if r.last else None)
            for r in delivery.recipients(ctx, entity_id, run_id)]  # fmt: skip


class PayslipEmailIn(Schema):
    employee_ids: list[UUID] = Field(min_length=1, max_length=delivery.MAX_EMAILS)
    lang: Lang = "en"
    confirm: bool = Field(default=False, description="Must be true: the user confirmed the send")


@router.post(f"{BASE}/runs/{{uuid:run_id}}/payslip-emails", response=list[PayslipEmailOut])
@requires("payroll.manage")
def send_payslips(
    request: HttpRequest, slug: str, entity_id: UUID, run_id: UUID, payload: PayslipEmailIn
) -> list[PayslipEmailOut]:
    """E-mail the chosen employees their payslip of a posted run, as confirmed by the user. Each
    attempt is recorded (sent or failed) and audited."""
    ctx = workspace_ctx(request, slug, entity_id)
    sent = delivery.email_payslips(ctx, entity_id, run_id, payload.employee_ids,
                                   lang=payload.lang, confirmed=payload.confirm)  # fmt: skip
    return [_email_out(e) for e in sent]
