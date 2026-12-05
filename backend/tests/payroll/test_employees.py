"""Employees and one month's pay (#297): salaries are seen only with payroll permissions, every
change is audited, the database keeps employees, and the month shows its rule set's status."""

from typing import Any
from uuid import UUID

import pytest
from django.db import DatabaseError, transaction

from fcp.core.db.rls import set_context
from fcp.modules.audit_log.models import AuditEvent
from fcp.modules.payroll.models import Employee

from ..ledger.conftest import books, join

pytestmark = pytest.mark.django_db
__all__ = ["books"]


def body(**extra: Any) -> dict[str, Any]:
    return {"code": "E01", "name": "Eleni Demo", "started_on": "2025-06-01",
            "monthly_salary": "3000.00", "social_insurance_no": "0000001",
            "tax_id": "00000001X", **extra}  # fmt: skip


def test_add_correct_and_preview_a_month(books: dict[str, Any]) -> None:
    c, base = books["client"], books["base"]
    made = c.post_json(f"{base}/payroll/employees", body())
    assert made.status_code == 201, made.content
    e = made.json()
    assert (e["code"], e["monthly_salary"], e["thirteenth_salary"]) == ("E01", "3000.00", False)
    again = c.post_json(f"{base}/payroll/employees", body(name="Other"))
    assert again.status_code == 422
    assert "code" in again.json()["errors"]

    month = c.get(f"{base}/payroll/employees/{e['id']}/month?month=2026-01-15").json()
    assert (month["month"], month["gross"], month["paye"], month["net"]) == (
        "2026-01-01", "3000.00", "164.63", "2491.87",
    )  # fmt: skip
    assert month["rules"]["id"] == "CY:PAY:2026"
    assert month["rules"]["verified"] is False
    assert month["rules"]["review_status"] == "PENDING"
    assert month["rules"]["sources"]
    # March with a bonus: the earlier months are assumed at the regular salary.
    march = c.get(f"{base}/payroll/employees/{e['id']}/month?month=2026-03-01&bonus=1000").json()
    assert march["gross"] == "4000.00"
    assert {ln["code"] for ln in march["lines"]} >= {"SI", "GHS", "COHESION", "HOLIDAY"}

    fixed = c.put_json(f"{base}/payroll/employees/{e['id']}",
                       body(monthly_salary="3200.00", left_on="2026-06-30"))  # fmt: skip
    assert fixed.status_code == 200, fixed.content
    assert fixed.json()["monthly_salary"] == "3200.00"
    late = c.get(f"{base}/payroll/employees/{e['id']}/month?month=2026-07-01")
    assert late.status_code == 422
    early = c.get(f"{base}/payroll/employees/{e['id']}/month?month=2024-01-01")
    assert early.status_code == 422  # not employed yet
    rules = c.get(f"{base}/payroll/rules?day=2025-05-01").json()
    assert rules["id"] == "CY:PAY:2025"
    assert rules["bands"][0] == {"up_to": "19500.00", "rate": "0"}
    set_context(tenant_id=UUID(books["ws"]["id"]))
    actions = set(AuditEvent.objects.filter(subject_id=e["id"]).values_list("action", flat=True))
    assert actions == {"payroll.employee.added", "payroll.employee.corrected"}


def test_salaries_need_payroll_permission(
    books: dict[str, Any], make_user: Any, api_client: Any
) -> None:
    c, base = books["client"], books["base"]
    assert c.post_json(f"{base}/payroll/employees", body()).status_code == 201
    slug = books["ws"]["slug"]
    viewer = join(c, slug, make_user("viewer@example.test"), api_client, "read_only")
    assert viewer.get(f"{base}/payroll/employees").status_code == 403
    clerk = join(c, slug, make_user("clerk@example.test"), api_client, "accountant")
    assert clerk.get(f"{base}/payroll/employees").status_code == 200
    reviewer = join(c, slug, make_user("rev@example.test"), api_client, "reviewer")
    assert reviewer.get(f"{base}/payroll/employees").status_code == 200
    assert reviewer.post_json(f"{base}/payroll/employees", body(code="E02")).status_code == 403


def test_the_database_keeps_employees(books: dict[str, Any]) -> None:
    c, base = books["client"], books["base"]
    made = c.post_json(f"{base}/payroll/employees", body()).json()
    set_context(tenant_id=UUID(books["ws"]["id"]))
    with pytest.raises(DatabaseError), transaction.atomic():
        Employee.objects.filter(id=made["id"]).delete()


def test_payroll_rule_sets_never_overlap() -> None:
    from fcp.modules.taxrules.models import PayrollRuleSet  # noqa: PLC0415

    seeded = PayrollRuleSet.objects.get(id="CY:PAY:2026")
    with pytest.raises(DatabaseError, match="overlaps"), transaction.atomic():
        PayrollRuleSet.objects.create(id="CY:PAY:X", jurisdiction="CY",
                                      effective_from=seeded.effective_from,
                                      parameters=seeded.parameters)  # fmt: skip
