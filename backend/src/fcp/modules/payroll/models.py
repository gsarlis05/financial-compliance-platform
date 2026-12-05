"""Employees (#297) and pay runs (#298). Synthetic data only outside approved environments.

- An employee is never deleted: one who leaves gets a leaving date, so past pay runs, payslips and
  the employee ledger keep pointing at them.
- A pay run is one month of one entity: a line per employee with what was paid, each contribution
  and PAYE, worked out with the rule set it pins (``rules``), and the draft journal entry it
  prepared. Runs and lines never change; a run whose entry was voided, rejected or reversed is
  cancelled (``cancelled_at``) and the month can be run again.
- A payment (net pay, contributions or PAYE) prepares a draft entry from a bank account. It is
  cancelled the same way when its entry ends.
"""

from django.conf import settings
from django.db import models

from fcp.core.db.models import TenantOwned


class Employee(TenantOwned):
    legal_entity = models.ForeignKey("tenancy.LegalEntity", on_delete=models.PROTECT,
                                     related_name="+")  # fmt: skip
    code = models.CharField(max_length=20)
    name = models.CharField(max_length=200)
    social_insurance_no = models.CharField(max_length=20, blank=True)
    tax_id = models.CharField(max_length=20, blank=True)  # Tax Identification Code
    started_on = models.DateField()
    left_on = models.DateField(null=True, blank=True)
    monthly_salary = models.DecimalField(max_digits=12, decimal_places=2)
    thirteenth_salary = models.BooleanField(default=False)  # paid a 13th salary in December
    # The employer pays the Holiday Fund contribution unless exempted for this employee.
    holiday_fund_exempt = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="+")  # fmt: skip

    class Meta:
        db_table = "payroll_employee"
        constraints = [
            models.UniqueConstraint(
                fields=["legal_entity", "code"], name="payroll_employee_code_unique"
            ),
            models.CheckConstraint(
                condition=models.Q(monthly_salary__gte=0), name="payroll_employee_salary_positive"
            ),
            models.CheckConstraint(
                condition=models.Q(left_on__isnull=True)
                | models.Q(left_on__gte=models.F("started_on")),
                name="payroll_employee_dates_ordered",
            ),
        ]


class PayRun(TenantOwned):
    legal_entity = models.ForeignKey("tenancy.LegalEntity", on_delete=models.PROTECT,
                                     related_name="+")  # fmt: skip
    month = models.DateField()  # the first day
    pay_date = models.DateField()  # the entry's accounting date
    rules = models.JSONField()  # the payroll rule set's id and values (``as_refs``)
    entry_id = models.UUIDField()
    gross = models.DecimalField(max_digits=14, decimal_places=2)
    employee_contributions = models.DecimalField(max_digits=14, decimal_places=2)
    employer_contributions = models.DecimalField(max_digits=14, decimal_places=2)
    paye = models.DecimalField(max_digits=14, decimal_places=2)
    net = models.DecimalField(max_digits=14, decimal_places=2)
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                    related_name="+")  # fmt: skip
    cancelled_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "payroll_pay_run"
        constraints = [
            models.UniqueConstraint(
                fields=["legal_entity", "month"],
                condition=models.Q(cancelled_at__isnull=True),
                name="payroll_one_run_a_month",
            ),
        ]


class PayRunLine(TenantOwned):
    run = models.ForeignKey(PayRun, on_delete=models.PROTECT, related_name="lines")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="+")
    salary = models.DecimalField(max_digits=12, decimal_places=2)
    overtime = models.DecimalField(max_digits=12, decimal_places=2)
    bonus = models.DecimalField(max_digits=12, decimal_places=2)
    thirteenth = models.DecimalField(max_digits=12, decimal_places=2)
    gross = models.DecimalField(max_digits=12, decimal_places=2)
    # [{"code", "payer", "base", "rate", "amount"}] as worked out
    contributions = models.JSONField()
    employee_contributions = models.DecimalField(max_digits=12, decimal_places=2)
    employer_contributions = models.DecimalField(max_digits=12, decimal_places=2)
    taxable = models.DecimalField(max_digits=12, decimal_places=2)
    ghs_base = models.DecimalField(max_digits=12, decimal_places=2)
    paye = models.DecimalField(max_digits=12, decimal_places=2)
    net = models.DecimalField(max_digits=12, decimal_places=2)
    # The calendar days employed in the month when not all of it (#304); null: the whole month.
    days = models.PositiveSmallIntegerField(null=True, blank=True)

    class Meta:
        db_table = "payroll_pay_run_line"
        constraints = [
            models.UniqueConstraint(fields=["run", "employee"], name="payroll_line_once"),
        ]


class PayRunPayment(TenantOwned):
    class Kind(models.TextChoices):
        NET = "NET"  # net pay to the employees
        CONTRIBUTIONS = "CONTRIBUTIONS"  # employee and employer contributions
        PAYE = "PAYE"  # income tax withheld

    run = models.ForeignKey(PayRun, on_delete=models.PROTECT, related_name="payments")
    kind = models.CharField(max_length=16, choices=Kind.choices)
    bank_account_id = models.UUIDField()
    paid_on = models.DateField()
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    entry_id = models.UUIDField()
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                    related_name="+")  # fmt: skip
    cancelled_at = models.DateTimeField(null=True, blank=True)
    # Net pay (#304): one employee's alone, or everyone's not yet paid; ``covers`` lists the
    # employees (ids as text) whose net pay it is.
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="+", null=True,
                                 blank=True)  # fmt: skip
    covers = models.JSONField(default=list, blank=True)

    class Meta:
        db_table = "payroll_pay_run_payment"
        constraints = [
            # Contributions and PAYE are paid once per run; net pay may be paid in parts.
            models.UniqueConstraint(
                fields=["run", "kind"],
                condition=models.Q(cancelled_at__isnull=True) & ~models.Q(kind="NET"),
                name="payroll_paid_once",
            ),
            models.CheckConstraint(
                condition=models.Q(employee__isnull=True) | models.Q(kind="NET"),
                name="payroll_payment_employee_net",
            ),
            models.CheckConstraint(
                condition=models.Q(amount__gt=0), name="payroll_payment_positive"
            ),
        ]
