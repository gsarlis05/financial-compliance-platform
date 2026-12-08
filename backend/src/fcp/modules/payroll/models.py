"""Employees (#297) and pay runs (#298). Synthetic data only outside approved environments.

- An employee is never deleted: one who leaves gets a leaving date, so past pay runs, payslips and
  the employee ledger keep pointing at them.
- A pay run is one month of one entity: a line per employee with what was paid, each contribution
  and PAYE, worked out with the rule set it pins (``rules``), and the draft journal entry it
  prepared. Runs and lines never change; a run whose entry was voided, rejected or reversed is
  cancelled (``cancelled_at``) and the month can be run again.
- A payment (net pay, contributions, provident fund or PAYE) prepares a draft entry from a bank
  account. It is cancelled the same way when its entry ends.
- Benefits in kind, a provident fund and the employee's personal tax deductions (#305) are
  recorded per employee: the values come from the employer or adviser, never invented here.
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
    # #305: a provident fund's contribution rates (fractions of the basic salary, by contract),
    # and the monthly value of benefits in kind (as valued by the employer or adviser).
    provident_employee_rate = models.DecimalField(max_digits=5, decimal_places=4, default=0)
    provident_employer_rate = models.DecimalField(max_digits=5, decimal_places=4, default=0)
    benefits_in_kind = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    # #306: where net pay goes (a SEPA file) and where payslips are e-mailed, when the user sends.
    iban = models.CharField(max_length=34, blank=True)
    email = models.EmailField(max_length=254, blank=True)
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
            models.CheckConstraint(
                condition=models.Q(
                    provident_employee_rate__gte=0,
                    provident_employee_rate__lt=1,
                    provident_employer_rate__gte=0,
                    provident_employer_rate__lt=1,
                    benefits_in_kind__gte=0,
                ),
                name="payroll_employee_provident_benefits",
            ),
        ]


class PersonalDeduction(TenantOwned):
    """An employee's personal tax deduction for a tax year (#305), as declared by the employee
    and checked by the employer or adviser: it lowers the income PAYE is worked out on."""

    class Kind(models.TextChoices):
        CHILDREN = "CHILDREN"
        HOUSING_INTEREST = "HOUSING_INTEREST"
        RENT = "RENT"
        GREEN = "GREEN"
        HOME_INSURANCE = "HOME_INSURANCE"
        OTHER = "OTHER"

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="deductions")
    year = models.PositiveSmallIntegerField()
    kind = models.CharField(max_length=20, choices=Kind.choices)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    note = models.CharField(max_length=200, blank=True)

    class Meta:
        db_table = "payroll_personal_deduction"
        constraints = [
            models.UniqueConstraint(fields=["employee", "year", "kind"],
                                    name="payroll_deduction_once"),
            models.CheckConstraint(condition=models.Q(amount__gt=0),
                                   name="payroll_deduction_positive"),
        ]  # fmt: skip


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
    # Benefits in kind (#305): taxable, not paid in cash, so not part of gross or net.
    benefits = models.DecimalField(max_digits=12, decimal_places=2, default=0)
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
        CONTRIBUTIONS = "CONTRIBUTIONS"  # employee and employer contributions (not the fund)
        PROVIDENT = "PROVIDENT"  # provident fund contributions (#305)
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


class PayslipEmail(TenantOwned):
    """A payslip e-mailed to an employee (#306): sent only when a user confirms the send, one
    record per attempt, so the run shows who was sent what and when."""

    class Status(models.TextChoices):
        SENT = "SENT"
        FAILED = "FAILED"

    run = models.ForeignKey(PayRun, on_delete=models.PROTECT, related_name="+")
    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="+")
    address = models.EmailField(max_length=254)
    lang = models.CharField(max_length=2, default="en")
    status = models.CharField(max_length=8, choices=Status.choices)
    error = models.CharField(max_length=500, blank=True)
    sent_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                related_name="+")  # fmt: skip

    class Meta:
        db_table = "payroll_payslip_email"
        indexes = [models.Index(fields=["run", "employee"], name="payroll_payslip_email_run")]
