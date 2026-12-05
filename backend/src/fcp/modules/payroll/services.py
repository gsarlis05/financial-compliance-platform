"""Employees and the month's pay of one employee (#297).

Employees are added and corrected by people with ``payroll.manage``; salaries are seen only with
``payroll.read`` (not by every reader of the books). Every change is in the audit trail. The
month's pay uses the payroll rule set in force on the first day of the month; until pay runs
exist (#298), the earlier months of the year are assumed paid at the regular salary.
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.db import IntegrityError, transaction

from fcp.core.errors import NotFoundError, ValidationFailedError
from fcp.modules.audit_log.api import record as audit
from fcp.modules.taxrules.api import PayrollRules, payroll_rules_for
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .calc import Employment, Pay, Payslip, payslip, year_at_salary
from .models import Employee

READ, MANAGE = "payroll.read", "payroll.manage"
CENT = Decimal("0.01")
MAX_AMOUNT = Decimal("1e9")


@dataclass(frozen=True)
class EmployeeInput:
    code: str
    name: str
    started_on: date
    monthly_salary: str
    left_on: date | None = None
    social_insurance_no: str = ""
    tax_id: str = ""
    thirteenth_salary: bool = False
    holiday_fund_exempt: bool = False


def _invalid(name: str, message: str) -> ValidationFailedError:
    return ValidationFailedError(message, field_errors={name: [message]})


def money(raw: str, name: str) -> Decimal:
    try:
        value = Decimal(str(raw))
    except InvalidOperation:
        raise _invalid(name, "Enter an amount such as 2500.00.") from None
    if (not value.is_finite() or value.quantize(CENT) != value or value < 0
            or value >= MAX_AMOUNT):  # fmt: skip
        raise _invalid(name, "Enter a positive amount with at most 2 decimals.")
    return value


def _fields(data: EmployeeInput) -> dict[str, object]:
    if data.left_on and data.left_on < data.started_on:
        raise _invalid("left_on", "The leaving date is before the starting date.")
    return {
        "code": data.code.strip(), "name": data.name.strip(),
        "started_on": data.started_on, "left_on": data.left_on,
        "monthly_salary": money(data.monthly_salary, "monthly_salary"),
        "social_insurance_no": data.social_insurance_no.strip(), "tax_id": data.tax_id.strip(),
        "thirteenth_salary": data.thirteenth_salary,
        "holiday_fund_exempt": data.holiday_fund_exempt,
    }  # fmt: skip


def _audit(ctx: WorkspaceContext, action: str, e: Employee, **changes: object) -> None:
    audit(
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action=f"payroll.employee.{action}",
        subject_type="employee",
        subject_id=e.id,
        entity_id=e.legal_entity_id,
        changes={"code": e.code, **{k: str(v) for k, v in changes.items()}},
    )


def employees(ctx: WorkspaceContext, entity_id: UUID) -> list[Employee]:
    entity = get_entity(ctx, entity_id, READ)
    return list(Employee.objects.filter(legal_entity_id=entity.id).order_by("code"))


def employee(ctx: WorkspaceContext, entity_id: UUID, employee_id: UUID) -> Employee:
    entity = get_entity(ctx, entity_id, READ)
    found = Employee.objects.filter(legal_entity_id=entity.id, id=employee_id).first()
    if found is None:
        raise NotFoundError("Employee not found.")
    return found


@transaction.atomic
def add_employee(ctx: WorkspaceContext, entity_id: UUID, data: EmployeeInput) -> Employee:
    entity = get_entity(ctx, entity_id, MANAGE)
    fields = _fields(data)
    try:
        with transaction.atomic():
            e = Employee.objects.create(tenant=ctx.tenant, legal_entity_id=entity.id,
                                        created_by=ctx.user, **fields)  # fmt: skip
    except IntegrityError:
        raise _invalid("code", "Another employee of this entity has this code.") from None
    _audit(ctx, "added", e, salary=e.monthly_salary, started_on=e.started_on)
    return e


@transaction.atomic
def correct_employee(
    ctx: WorkspaceContext, entity_id: UUID, employee_id: UUID, data: EmployeeInput
) -> Employee:
    get_entity(ctx, entity_id, MANAGE)
    e = employee(ctx, entity_id, employee_id)
    fields = _fields(data)
    before = {k: getattr(e, k) for k in fields}
    for key, value in fields.items():
        setattr(e, key, value)
    try:
        with transaction.atomic():
            e.save()
    except IntegrityError:
        raise _invalid("code", "Another employee of this entity has this code.") from None
    changed = {k: f"{before[k]} -> {v}" for k, v in fields.items() if before[k] != v}
    if changed:
        _audit(ctx, "corrected", e, **changed)
    return e


def rules_for_month(ctx: WorkspaceContext, entity_id: UUID, month: date) -> PayrollRules:
    entity = get_entity(ctx, entity_id, READ)
    return payroll_rules_for(entity.jurisdiction, month.replace(day=1))


def employment(e: Employee) -> Employment:
    return Employment(e.monthly_salary, e.thirteenth_salary, e.holiday_fund_exempt)


def month_preview(
    ctx: WorkspaceContext, entity_id: UUID, employee_id: UUID, month: date, pay: Pay
) -> Payslip:
    """One month's pay, the earlier months of the year assumed paid at the regular salary."""
    e = employee(ctx, entity_id, employee_id)
    first = month.replace(day=1)
    if first < e.started_on.replace(day=1) or (e.left_on and first > e.left_on):
        raise _invalid("month", "The employee is not employed in this month.")
    rules = rules_for_month(ctx, entity_id, first)
    work = employment(e)
    start = e.started_on.month if e.started_on.year == first.year else 1
    ytd = year_at_salary(rules, work, first.month, start)
    return payslip(rules, work, first.month, pay, ytd)
