"""Payroll rule sets (#305): re-seed with the deduction caps (provident fund, contributions) and
where benefits in kind count. Idempotent; never changes the verification fields."""

from typing import Any

from django.db import migrations

from fcp.modules.taxrules.payroll_rules import seed_payroll


def seed(apps: Any, schema_editor: Any) -> None:
    del schema_editor
    seed_payroll(apps.get_model("taxrules", "PayrollRuleSet"))


class Migration(migrations.Migration):
    dependencies = [("taxrules", "0004_payroll_rule_sets")]

    operations = [migrations.RunPython(seed, migrations.RunPython.noop)]
