"""Payroll rule sets (#297): seeded from ``data/cy_payroll.json``; windows never overlap.

Seeding is idempotent (by id) and never changes the verification fields.
"""

from typing import Any

from django.db import migrations, models

from fcp.modules.taxrules.payroll_rules import seed_payroll


def seed(apps: Any, schema_editor: Any) -> None:
    del schema_editor
    seed_payroll(apps.get_model("taxrules", "PayrollRuleSet"))


GUARD = """
CREATE OR REPLACE FUNCTION taxrules_payroll_no_overlap() RETURNS trigger LANGUAGE plpgsql AS
$$
BEGIN
    IF EXISTS (
        SELECT 1 FROM taxrules_payroll_rule_set o
         WHERE o.id <> NEW.id AND o.jurisdiction = NEW.jurisdiction
           AND daterange(o.effective_from, o.effective_to, '[]')
               && daterange(NEW.effective_from, NEW.effective_to, '[]')
    ) THEN
        RAISE EXCEPTION 'payroll rule set % overlaps another for %', NEW.id, NEW.jurisdiction
            USING ERRCODE = 'exclusion_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER taxrules_payroll_no_overlap BEFORE INSERT OR UPDATE ON taxrules_payroll_rule_set
    FOR EACH ROW EXECUTE FUNCTION taxrules_payroll_no_overlap();
"""
REVERSE = """
DROP TRIGGER IF EXISTS taxrules_payroll_no_overlap ON taxrules_payroll_rule_set;
DROP FUNCTION IF EXISTS taxrules_payroll_no_overlap();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("taxrules", "0003_corrections"),
    ]

    operations = [
        migrations.CreateModel(
            name="PayrollRuleSet",
            fields=[
                (
                    "id",
                    models.CharField(max_length=40, primary_key=True, serialize=False),
                ),
                ("jurisdiction", models.CharField(max_length=2)),
                ("effective_from", models.DateField()),
                ("effective_to", models.DateField(blank=True, null=True)),
                ("parameters", models.JSONField()),
                ("sources", models.JSONField(default=list)),
                ("verified", models.BooleanField(default=False)),
                ("verification_note", models.CharField(blank=True, max_length=1000)),
                ("verified_by", models.CharField(blank=True, max_length=200)),
                ("verified_on", models.DateField(blank=True, null=True)),
            ],
            options={
                "db_table": "taxrules_payroll_rule_set",
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            ("effective_to__isnull", True),
                            ("effective_to__gte", models.F("effective_from")),
                            _connector="OR",
                        ),
                        name="taxrules_payroll_window_ordered",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("verified", False),
                            models.Q(
                                models.Q(("verified_by", ""), _negated=True),
                                ("verified_on__isnull", False),
                            ),
                            _connector="OR",
                        ),
                        name="taxrules_payroll_verified_by_whom",
                    ),
                ],
            },
        ),
        migrations.RunSQL(GUARD, REVERSE),
        migrations.RunPython(seed, migrations.RunPython.noop),
    ]
