"""Isolation and history for pay runs (#298), enforced by the database.

- FORCE row-level security and composite tenant keys (run to entity, line to run and employee,
  payment to run).
- A pay run and a payment are never deleted and can only be cancelled (their entry was voided,
  rejected or reversed), once. The lines of a run never change.
"""

from django.db import migrations

from fcp.core.db.operations import composite_tenant_fk, tenant_isolation

TABLES = ("payroll_pay_run", "payroll_pay_run_line", "payroll_pay_run_payment")


def _cancel_only(table: str, what: str) -> str:
    return f"""
CREATE OR REPLACE FUNCTION {table}_guard() RETURNS trigger LANGUAGE plpgsql AS
$$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION '{what}s are kept' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF OLD.cancelled_at IS NOT NULL OR NEW.cancelled_at IS NULL
       OR (to_jsonb(NEW) - 'cancelled_at') IS DISTINCT FROM (to_jsonb(OLD) - 'cancelled_at') THEN
        RAISE EXCEPTION 'a {what} can only be cancelled'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    RETURN NEW;
END;
$$;
CREATE TRIGGER {table}_guard BEFORE UPDATE OR DELETE ON {table}
    FOR EACH ROW EXECUTE FUNCTION {table}_guard();
"""


def _drop(table: str) -> str:
    return f"""
DROP TRIGGER IF EXISTS {table}_guard ON {table};
DROP FUNCTION IF EXISTS {table}_guard();
"""


LINES = """
CREATE OR REPLACE FUNCTION payroll_pay_run_line_append_only() RETURNS trigger LANGUAGE plpgsql AS
$$
BEGIN
    RAISE EXCEPTION 'pay run lines are append-only'
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$;
CREATE TRIGGER payroll_pay_run_line_append_only BEFORE UPDATE OR DELETE ON payroll_pay_run_line
    FOR EACH ROW EXECUTE FUNCTION payroll_pay_run_line_append_only();
"""
LINES_REVERSE = """
DROP TRIGGER IF EXISTS payroll_pay_run_line_append_only ON payroll_pay_run_line;
DROP FUNCTION IF EXISTS payroll_pay_run_line_append_only();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core_db", "0001_rls_functions"),
        ("tenancy", "0003_tenant_ids_function"),
        ("payroll", "0003_pay_runs"),
    ]

    operations = [
        *[op for t in TABLES for op in tenant_isolation(t)],
        composite_tenant_fk("payroll_pay_run", "legal_entity_id", "tenancy_legal_entity"),
        composite_tenant_fk("payroll_pay_run_line", "run_id", "payroll_pay_run"),
        composite_tenant_fk("payroll_pay_run_line", "employee_id", "payroll_employee"),
        composite_tenant_fk("payroll_pay_run_payment", "run_id", "payroll_pay_run"),
        migrations.RunSQL(_cancel_only("payroll_pay_run", "pay run"), _drop("payroll_pay_run")),
        migrations.RunSQL(
            _cancel_only("payroll_pay_run_payment", "payroll payment"),
            _drop("payroll_pay_run_payment"),
        ),
        migrations.RunSQL(LINES, LINES_REVERSE),
    ]
