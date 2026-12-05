import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import fcp.core.ids


class Migration(migrations.Migration):
    initial = True

    dependencies = [
        ("tenancy", "0010_multi_currency_switch"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="Employee",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=fcp.core.ids.uuid7,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("code", models.CharField(max_length=20)),
                ("name", models.CharField(max_length=200)),
                ("social_insurance_no", models.CharField(blank=True, max_length=20)),
                ("tax_id", models.CharField(blank=True, max_length=20)),
                ("started_on", models.DateField()),
                ("left_on", models.DateField(blank=True, null=True)),
                (
                    "monthly_salary",
                    models.DecimalField(decimal_places=2, max_digits=12),
                ),
                ("thirteenth_salary", models.BooleanField(default=False)),
                ("holiday_fund_exempt", models.BooleanField(default=False)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "legal_entity",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="tenancy.legalentity",
                    ),
                ),
                (
                    "tenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="tenancy.tenant",
                    ),
                ),
            ],
            options={
                "db_table": "payroll_employee",
                "constraints": [
                    models.UniqueConstraint(
                        fields=("legal_entity", "code"),
                        name="payroll_employee_code_unique",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("monthly_salary__gte", 0)),
                        name="payroll_employee_salary_positive",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("left_on__isnull", True),
                            ("left_on__gte", models.F("started_on")),
                            _connector="OR",
                        ),
                        name="payroll_employee_dates_ordered",
                    ),
                ],
            },
        ),
    ]
