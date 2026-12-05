"""Employees (#297). Synthetic data only outside approved environments (CLAUDE.md).

An employee is never deleted: one who leaves gets a leaving date, so past pay runs, payslips and
the employee ledger keep pointing at them.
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
