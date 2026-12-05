"""Isolation for employees (#297), enforced by the database.

- FORCE row-level security and a composite tenant key to the legal entity.
- An employee is never deleted: one who leaves gets a leaving date, so pay runs, payslips and the
  employee ledger keep pointing at them.
"""

from django.db import migrations

from fcp.core.db.operations import composite_tenant_fk, tenant_isolation

GUARD = """
CREATE OR REPLACE FUNCTION payroll_employee_kept() RETURNS trigger LANGUAGE plpgsql AS
$$
BEGIN
    RAISE EXCEPTION 'employees are kept; record a leaving date instead'
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$;
CREATE TRIGGER payroll_employee_kept BEFORE DELETE ON payroll_employee
    FOR EACH ROW EXECUTE FUNCTION payroll_employee_kept();
"""
REVERSE = """
DROP TRIGGER IF EXISTS payroll_employee_kept ON payroll_employee;
DROP FUNCTION IF EXISTS payroll_employee_kept();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core_db", "0001_rls_functions"),
        ("tenancy", "0003_tenant_ids_function"),
        ("payroll", "0001_initial"),
    ]

    operations = [
        *tenant_isolation("payroll_employee"),
        composite_tenant_fk("payroll_employee", "legal_entity_id", "tenancy_legal_entity"),
        migrations.RunSQL(GUARD, REVERSE),
    ]
