"""Pay runs and payments (#298): a run is a balanced draft entry through the normal approval, a
month has one live run, the year to date carries from the runs, payments follow a posted run once
each, and the database keeps the history."""

from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest
from django.db import DatabaseError, transaction

from fcp.core.db.rls import set_context
from fcp.modules.audit_log.models import AuditEvent
from fcp.modules.payroll.models import PayRun, PayRunLine, PayRunPayment

from ..ledger.conftest import books, join
from ..ledger.test_closing import no_approval
from ..ledger.test_dimensions import commit_point
from ..ledger.test_entries import act
from .test_employees import body

pytestmark = pytest.mark.django_db
__all__ = ["books"]


@pytest.fixture
def staff(books: dict[str, Any]) -> dict[str, Any]:
    no_approval(books)
    c, base = books["client"], books["base"]
    eleni = c.post_json(f"{base}/payroll/employees", body()).json()
    nikos = c.post_json(f"{base}/payroll/employees",
                        body(code="E02", name="Nikos Demo", monthly_salary="8000.00",
                             started_on="2026-02-01", thirteenth_salary=True)).json()  # fmt: skip
    gone = c.post_json(f"{base}/payroll/employees",
                       body(code="E03", name="Gone Demo", left_on="2025-12-31")).json()  # fmt: skip
    bank = c.post_json(f"{base}/bank-accounts",
                       {"ledger_account_id": books["accounts"]["1300"]["id"],
                        "name": "Current account"})  # fmt: skip
    assert bank.status_code == 201, bank.content
    return {**books, "eleni": eleni, "nikos": nikos, "gone": gone, "bank": bank.json()}


def sums(postings: list[dict[str, str]]) -> tuple[Decimal, Decimal]:
    return (sum((Decimal(p["debit"]) for p in postings), Decimal(0)),
            sum((Decimal(p["credit"]) for p in postings), Decimal(0)))  # fmt: skip


def test_prepare_a_run_as_a_balanced_draft(staff: dict[str, Any]) -> None:
    c, base = staff["client"], staff["base"]
    preview = c.post_json(f"{base}/payroll/runs/preview", {"month": "2026-01-20"})
    assert preview.status_code == 200, preview.content
    p = preview.json()
    # Only Eleni is employed in January (Nikos starts in February, E03 left in 2025).
    assert [ln["employee_code"] for ln in p["lines"]] == ["E01"]
    assert (p["month"], p["pay_date"]) == ("2026-01-01", "2026-01-31")
    t = p["totals"]
    assert (t["gross"], t["paye"], t["net"], t["cost"]) == ("3000.00", "164.63", "2491.87",
                                                            "3702.00")  # fmt: skip
    debit, credit = sums(p["postings"])
    assert debit == credit == Decimal("3702.00")
    refs = {x["reference"]: x for x in p["postings"] if x["reference"]}
    assert set(refs) == {"PAYROLL-NET", "PAYROLL-PAYE", "PAYROLL-SI", "PAYROLL-GHS",
                         "PAYROLL-COHESION", "PAYROLL-REDUNDANCY", "PAYROLL-HRDF",
                         "PAYROLL-HOLIDAY"}  # fmt: skip
    assert refs["PAYROLL-SI"]["credit"] == "528.00"  # employee and employer
    assert all(x["account_code"] == "2140" for x in refs.values())
    assert p["rules"]["id"] == "CY:PAY:2026"
    assert p["rules"]["verified"] is False
    set_context(tenant_id=UUID(staff["ws"]["id"]))
    assert not PayRun.objects.exists()  # a preview saves nothing

    made = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01"})
    assert made.status_code == 201, made.content
    run = made.json()
    assert (run["entry_status"], run["live"], run["employees"]) == ("DRAFT", True, 1)
    assert run["totals"]["net"] == "2491.87"
    entry = c.get(f"{base}/journal-entries/{run['entry_id']}").json()
    assert entry["status"] == "DRAFT"
    assert entry["accounting_date"] == "2026-01-31"
    again = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-15"})
    assert again.status_code == 409
    actions = set(AuditEvent.objects.filter(subject_id=run["id"]).values_list("action", flat=True))
    assert actions == {"payroll.run.prepared"}


def test_the_year_to_date_carries_from_the_runs(staff: dict[str, Any]) -> None:
    c, base = staff["client"], staff["base"]
    e = staff["eleni"]["id"]
    lines = [{"employee_id": e, "bonus": "6000"}]
    jan = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01", "lines": lines})
    assert jan.status_code == 201, jan.content
    assert act(staff, jan.json()["entry_id"], "post").status_code == 200
    # February after a January with a bonus: more PAYE than at the salary alone.
    feb = c.post_json(f"{base}/payroll/runs/preview", {"month": "2026-02-01"}).json()
    eleni = next(ln for ln in feb["lines"] if ln["employee_code"] == "E01")
    assert eleni["assumed_months"] == []
    alone = c.get(f"{base}/payroll/employees/{e}/month?month=2026-02-01").json()
    assert alone["paye"] == eleni["paye"]
    assert alone["assumption"] == "The year to date is taken from the pay runs."
    assert alone["assumed_months"] == []
    # March previewed without a February run: February is assumed paid at the salary.
    mar = c.get(f"{base}/payroll/employees/{e}/month?month=2026-03-01").json()
    assert "(02)" in mar["assumption"]
    assert mar["assumed_months"] == [2]
    # Nikos started in February: no month before it is assumed.
    feb_nikos = next(ln for ln in feb["lines"] if ln["employee_code"] == "E02")
    assert feb_nikos["assumed_months"] == []
    # December pays the 13th salary by default to those who are paid one, for the months worked
    # (#304): Nikos started in February, 8,000 x 11 / 12.
    dec = c.post_json(f"{base}/payroll/runs/preview", {"month": "2026-12-01"}).json()
    nikos = next(ln for ln in dec["lines"] if ln["employee_code"] == "E02")
    assert nikos["thirteenth"] == "7333.33"
    assert next(ln for ln in dec["lines"] if ln["employee_code"] == "E01")["thirteenth"] == "0.00"


def test_a_voided_run_frees_the_month(staff: dict[str, Any]) -> None:
    c, base = staff["client"], staff["base"]
    first = c.post_json(f"{base}/payroll/runs", {"month": "2026-02-01"}).json()
    assert act(staff, first["entry_id"], "void").status_code == 200
    second = c.post_json(f"{base}/payroll/runs", {"month": "2026-02-01", "pay_date": "2026-02-25"})
    assert second.status_code == 201, second.content
    assert second.json()["pay_date"] == "2026-02-25"
    listed = c.get(f"{base}/payroll/runs").json()
    assert [(r["live"], r["entry_status"]) for r in listed] == [(True, "DRAFT"), (False, "VOID")]
    assert len(listed[0]["lines"]) == 2

    # A posted run that is reversed (the reversal posted) frees the month too.
    assert act(staff, second.json()["entry_id"], "post").status_code == 200
    blocked = c.post_json(f"{base}/payroll/runs", {"month": "2026-02-01"})
    assert blocked.status_code == 409
    reversal = act(staff, second.json()["entry_id"], "reverse", body={"reason": "Wrong bonus"})
    assert reversal.status_code == 201, reversal.content
    assert act(staff, reversal.json()["id"], "post").status_code == 200
    third = c.post_json(f"{base}/payroll/runs", {"month": "2026-02-01"})
    assert third.status_code == 201, third.content
    statuses = [r["entry_status"] for r in c.get(f"{base}/payroll/runs").json()]
    assert statuses == ["DRAFT", "REVERSED", "VOID"]


def test_payments_follow_a_posted_run_once_each(staff: dict[str, Any]) -> None:
    c, base = staff["client"], staff["base"]
    run = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01"}).json()
    url = f"{base}/payroll/runs/{run['id']}/payments"
    pay = {"kind": "NET", "bank_account_id": staff["bank"]["id"], "paid_on": "2026-01-31"}
    early = c.post_json(url, pay)
    assert early.status_code == 409  # the run's entry is not posted yet
    assert act(staff, run["entry_id"], "post").status_code == 200

    net = c.post_json(url, pay)
    assert net.status_code == 201, net.content
    paid = net.json()["payments"]
    assert [(p["kind"], p["amount"], p["entry_status"]) for p in paid] == [
        ("NET", "2491.87", "DRAFT")]  # fmt: skip
    entry = c.get(f"{base}/journal-entries/{paid[0]['entry_id']}").json()
    lines = {(ln["account_id"], ln["debit"], ln["credit"]) for ln in entry["lines"]}
    acc = staff["accounts"]
    assert lines == {(acc["2140"]["id"], "2491.87", "0.00"), (acc["1300"]["id"], "0.00", "2491.87")}
    assert c.post_json(url, pay).status_code == 409  # paid once

    contrib = c.post_json(url, {**pay, "kind": "CONTRIBUTIONS"})
    assert contrib.status_code == 201, contrib.content
    amount = next(p for p in contrib.json()["payments"] if p["kind"] == "CONTRIBUTIONS")["amount"]
    assert amount == "1045.50"  # 343.50 employee + 702.00 employer
    paye = c.post_json(url, {**pay, "kind": "PAYE"})
    assert paye.status_code == 201
    # A voided payment can be prepared again.
    assert act(staff, paid[0]["entry_id"], "void").status_code == 200
    redo = c.post_json(url, pay)
    assert redo.status_code == 201, redo.content
    nets = [p for p in redo.json()["payments"] if p["kind"] == "NET"]
    assert [p["live"] for p in nets] == [False, True]

    # Posted run and payments: payroll liabilities clear to zero.
    for p in redo.json()["payments"]:
        if p["live"]:
            assert act(staff, p["entry_id"], "post").status_code == 200
    commit_point()
    tb = c.get(f"{base}/reports/trial-balance?as_of=2026-01-31").json()
    owed = [r for r in tb["rows"] if r["account_id"] == acc["2140"]["id"]]
    assert not owed or owed[0]["debit"] == owed[0]["credit"]

    # A run with live payments cannot be replaced.
    bad = c.post_json(url, {**pay, "kind": "OTHER"})
    assert bad.status_code == 422
    closed = c.post_json(url, {**pay, "bank_account_id": staff["eleni"]["id"]})
    assert closed.status_code in (404, 409)


def test_validation_and_permissions(staff: dict[str, Any], make_user: Any, api_client: Any) -> None:
    c, base = staff["client"], staff["base"]
    lines = [{"employee_id": staff["gone"]["id"]}]
    gone = c.post_json(f"{base}/payroll/runs/preview", {"month": "2026-01-01", "lines": lines})
    assert gone.status_code == 422
    twice = c.post_json(f"{base}/payroll/runs/preview", {"month": "2026-03-01", "lines": [
        {"employee_id": staff["eleni"]["id"]}, {"employee_id": staff["eleni"]["id"]}]})  # fmt: skip
    assert twice.status_code == 422
    nobody = c.post_json(f"{base}/payroll/runs/preview", {"month": "2024-01-01"})
    assert nobody.status_code in (404, 422)
    amount = c.post_json(f"{base}/payroll/runs/preview", {"month": "2026-03-01", "lines": [
        {"employee_id": staff["eleni"]["id"], "bonus": "-5"}]})  # fmt: skip
    assert amount.status_code == 422

    slug = staff["ws"]["slug"]
    viewer = join(c, slug, make_user("viewer@example.test"), api_client, "read_only")
    assert viewer.get(f"{base}/payroll/runs").status_code == 403
    reviewer = join(c, slug, make_user("rev@example.test"), api_client, "reviewer")
    assert reviewer.post_json(f"{base}/payroll/runs/preview",
                              {"month": "2026-03-01"}).status_code == 200  # fmt: skip
    assert reviewer.post_json(f"{base}/payroll/runs", {"month": "2026-03-01"}).status_code == 403
    clerk = join(c, slug, make_user("clerk@example.test"), api_client, "accountant")
    assert clerk.post_json(f"{base}/payroll/runs", {"month": "2026-03-01"}).status_code == 201


def test_the_database_keeps_runs(staff: dict[str, Any]) -> None:
    c, base = staff["client"], staff["base"]
    run = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01"}).json()
    set_context(tenant_id=UUID(staff["ws"]["id"]))
    for change in (
        lambda: PayRun.objects.filter(id=run["id"]).update(net=Decimal("1.00")),
        lambda: PayRun.objects.filter(id=run["id"]).delete(),
        lambda: PayRunLine.objects.filter(run_id=run["id"]).update(paye=Decimal("0.00")),
        lambda: PayRunLine.objects.filter(run_id=run["id"]).delete(),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()
    assert not PayRunPayment.objects.exists()
