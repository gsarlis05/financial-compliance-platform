"""Employees and the month's pay of one employee (#297).

Employees are added and corrected by people with ``payroll.manage``; salaries are seen only with
``payroll.read`` (not by every reader of the books). Every change is in the audit trail. The
month's pay uses the payroll rule set in force on the first day of the month. Pay runs, and the
month's pay of one employee worked out from them, are in ``runs`` (#298).
"""

from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.validators import validate_email
from django.db import IntegrityError, transaction

from fcp.core.errors import NotFoundError, ValidationFailedError
from fcp.modules.audit_log.api import record as audit
from fcp.modules.banking.api import valid_iban
from fcp.modules.taxrules.api import PayrollRules, payroll_rules_for
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .calc import MONTHS, Employment, months_worked, thirteenth_salary
from .models import Employee, PersonalDeduction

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
    provident_employee_rate: str = "0"  # a fraction, e.g. 0.05 for 5%
    provident_employer_rate: str = "0"
    benefits_in_kind: str = "0.00"  # a month's value
    iban: str = ""  # net pay goes here (#306)
    email: str = ""  # payslips are e-mailed here, when the user sends them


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


def rate(raw: str, name: str) -> Decimal:
    """A fraction below one with at most four decimals, e.g. 0.05 for 5%."""
    try:
        value = Decimal(str(raw))
    except InvalidOperation:
        raise _invalid(name, "Enter a rate such as 0.05 for 5%.") from None
    if not value.is_finite() or not Decimal(0) <= value < 1 or value != value.quantize(
            Decimal("0.0001")):  # fmt: skip
        raise _invalid(name, "Enter a rate from 0 to below 1, such as 0.05 for 5%.")
    return value


def _email(raw: str) -> str:
    value = raw.strip()
    if value:
        try:
            validate_email(value)
        except DjangoValidationError:
            raise _invalid("email", "Enter an e-mail address such as name@example.com.") from None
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
        "provident_employee_rate": rate(data.provident_employee_rate, "provident_employee_rate"),
        "provident_employer_rate": rate(data.provident_employer_rate, "provident_employer_rate"),
        "benefits_in_kind": money(data.benefits_in_kind, "benefits_in_kind"),
        "iban": valid_iban(data.iban), "email": _email(data.email),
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


def employment(e: Employee, year: int) -> Employment:
    """The employee's terms for the tax year: a leaver's last month ends the year's estimate."""
    last = e.left_on.month if e.left_on and e.left_on.year == year else MONTHS
    thirteenth = thirteenth_salary(e.monthly_salary, months_worked(year, e.started_on, e.left_on))
    deductions = sum((d.amount for d in PersonalDeduction.objects.filter(employee=e, year=year)),
                     Decimal(0))  # fmt: skip
    return Employment(e.monthly_salary, e.thirteenth_salary, e.holiday_fund_exempt, last,
                      thirteenth, e.provident_employee_rate, e.provident_employer_rate,
                      e.benefits_in_kind, deductions)  # fmt: skip


# --- personal deductions (#305) ----------------------------------------------------------------


def deductions(ctx: WorkspaceContext, entity_id: UUID, employee_id: UUID,
               year: int) -> list[PersonalDeduction]:  # fmt: skip
    e = employee(ctx, entity_id, employee_id)
    return list(PersonalDeduction.objects.filter(employee=e, year=year).order_by("kind"))


@transaction.atomic
def set_deductions(
    ctx: WorkspaceContext, entity_id: UUID, employee_id: UUID, year: int,
    items: list[tuple[str, str, str]],
) -> list[PersonalDeduction]:  # fmt: skip
    """Replace the employee's personal deductions for the year with ``items`` (kind, amount,
    note). They apply to pay runs prepared from now on; earlier runs keep what they used."""
    get_entity(ctx, entity_id, MANAGE)
    e = employee(ctx, entity_id, employee_id)
    kinds = [k for k, _, _ in items]
    if any(k not in PersonalDeduction.Kind.values for k in kinds):
        raise _invalid("items", "Unknown kind of deduction.")
    if len(set(kinds)) != len(kinds):
        raise _invalid("items", "Each kind of deduction once a year.")
    parsed = [(k, money(a, "amount"), n.strip()[:200]) for k, a, n in items]
    before = {d.kind: d.amount for d in PersonalDeduction.objects.filter(employee=e, year=year)}
    PersonalDeduction.objects.filter(employee=e, year=year).delete()
    PersonalDeduction.objects.bulk_create(
        PersonalDeduction(tenant=ctx.tenant, employee=e, year=year, kind=k, amount=a, note=n)
        for k, a, n in parsed if a > 0
    )  # fmt: skip
    after = {k: a for k, a, _ in parsed if a > 0}
    if before != after:
        _audit(
            ctx,
            "deductions.set",
            e,
            year=year,
            deductions=", ".join(f"{k} {a}" for k, a in sorted(after.items())) or "none",
        )
    return deductions(ctx, entity_id, employee_id, year)
