"""Joiners, leavers and paying one employee (#304): a part month is paid for its calendar days,
a leaver's net pay can be paid alone, and every net-pay payment says whose net pay it is."""

from decimal import Decimal
from typing import Any

import pytest

from ..ledger.conftest import books
from ..ledger.test_entries import act
from .test_employees import body
from .test_runs import staff

pytestmark = pytest.mark.django_db
__all__ = ["books", "staff"]


@pytest.fixture
def april(staff: dict[str, Any]) -> dict[str, Any]:
    """April 2026: Eleni and Nikos all month, Petros leaving on 10 April, Maria joining on the
    17th; the run is posted."""
    c, base = staff["client"], staff["base"]
    petros = c.post_json(f"{base}/payroll/employees",
                         body(code="E04", name="Petros Demo", started_on="2026-01-01",
                              left_on="2026-04-10", thirteenth_salary=True)).json()  # fmt: skip
    maria = c.post_json(f"{base}/payroll/employees",
                        body(code="E05", name="Maria Demo", started_on="2026-04-17",
                             monthly_salary="2400.00")).json()  # fmt: skip
    made = c.post_json(f"{base}/payroll/runs", {"month": "2026-04-01"})
    assert made.status_code == 201, made.content
    run = made.json()
    assert act(staff, run["entry_id"], "post").status_code == 200
    return {**staff, "petros": petros, "maria": maria, "run": run}


def line(run: dict[str, Any], code: str) -> dict[str, Any]:
    return next(ln for ln in run["lines"] if ln["employee_code"] == code)


def test_part_months_are_paid_for_their_calendar_days(april: dict[str, Any]) -> None:
    run = april["run"]
    full = line(run, "E01")
    assert (full["salary"], full["days"], full["month_days"]) == ("3000.00", None, 30)
    petros = line(run, "E04")
    assert (petros["salary"], petros["days"]) == ("1000.00", 10)  # 3,000 x 10 / 30
    # His 13th salary comes with his last month, for the months worked: 3,000 x 3 1/3 / 12.
    assert petros["thirteenth"] == "833.33"
    assert line(run, "E05")["thirteenth"] == "0.00"  # not paid one, and not leaving
    maria = line(run, "E05")
    assert (maria["salary"], maria["days"]) == ("1120.00", 14)  # 2,400 x 14 / 30 (17th-30th)

    # The single-month view gives the same salary and days.
    c, base = april["client"], april["base"]
    month = c.get(f"{base}/payroll/employees/{april['maria']['id']}/month?month=2026-04-01")
    assert month.status_code == 200, month.content
    assert (month.json()["salary"], month.json()["days"]) == ("1120.00", 14)
    # An earlier month without a run is assumed paid for its days: Maria's May is a full month.
    may = c.get(f"{base}/payroll/employees/{april['maria']['id']}/month?month=2026-05-01").json()
    assert (may["salary"], may["days"], may["month_days"]) == ("2400.00", None, 31)
    # Petros is not employed in May.
    gone = c.get(f"{base}/payroll/employees/{april['petros']['id']}/month?month=2026-05-01")
    assert gone.status_code == 422

    # A leaver's taxable pay: the part month and the 13th salary, less SI and GHS.
    taxable = Decimal(petros["taxable"])
    assert taxable < Decimal("1833.33")
    payslip = c.get(f"{base}/payroll/runs/{run['id']}/payslips?employee_id="
                    f"{april['petros']['id']}")  # fmt: skip
    assert payslip.status_code == 200


def test_one_employees_net_pay_is_paid_alone(april: dict[str, Any]) -> None:
    c, base, run = april["client"], april["base"], april["run"]
    url = f"{base}/payroll/runs/{run['id']}/payments"
    pay = {"kind": "NET", "bank_account_id": april["bank"]["id"], "paid_on": "2026-04-10"}
    petros_id, net = april["petros"]["id"], line(run, "E04")["net"]

    alone = c.post_json(url, {**pay, "employee_id": petros_id})
    assert alone.status_code == 201, alone.content
    [p] = alone.json()["payments"]
    assert (p["amount"], p["employee_id"], p["covers"]) == (net, petros_id, [petros_id])
    assert line(alone.json(), "E04")["net_paid"] is True
    assert line(alone.json(), "E01")["net_paid"] is False
    entry = c.get(f"{base}/journal-entries/{p['entry_id']}").json()
    assert "net pay of E04 Petros Demo" in entry["description"]
    assert {ln["debit"] for ln in entry["lines"]} == {net, "0.00"}

    # Not twice, and only net pay goes to one employee.
    assert c.post_json(url, {**pay, "employee_id": petros_id}).status_code == 409
    assert c.post_json(url, {**pay, "kind": "PAYE", "employee_id": petros_id}).status_code == 422
    outsider = c.post_json(url, {**pay, "employee_id": april["gone"]["id"]})
    assert outsider.status_code == 422

    # Everyone else's net pay, at month end, leaves Petros out.
    rest = c.post_json(url, {**pay, "paid_on": "2026-04-30"})
    assert rest.status_code == 201, rest.content
    others = [p for p in rest.json()["payments"] if p["employee_id"] is None]
    expected = Decimal(run["totals"]["net"]) - Decimal(net)
    assert Decimal(others[0]["amount"]) == expected
    assert petros_id not in others[0]["covers"]
    assert len(others[0]["covers"]) == len(run["lines"]) - 1
    assert c.post_json(url, pay).status_code == 409  # everyone's net pay is prepared

    # Voiding the separate payment lets it be prepared again; the rest stays paid.
    assert act(april, p["entry_id"], "void").status_code == 200
    again = c.post_json(url, {**pay, "employee_id": petros_id})
    assert again.status_code == 201, again.content
    live = [x for x in again.json()["payments"] if x["live"]]
    assert sorted(x["amount"] for x in live) == sorted([net, others[0]["amount"]])


def test_the_employee_ledger_follows_whose_net_pay_was_paid(april: dict[str, Any]) -> None:
    c, base, run = april["client"], april["base"], april["run"]
    url = f"{base}/payroll/runs/{run['id']}/payments"
    pay = {"kind": "NET", "bank_account_id": april["bank"]["id"], "paid_on": "2026-04-10",
           "employee_id": april["petros"]["id"]}  # fmt: skip
    made = c.post_json(url, pay).json()
    assert act(april, made["payments"][0]["entry_id"], "post").status_code == 200
    book = c.get(f"{base}/payroll/ledger?date_from=2026-04-01&date_to=2026-04-30").json()
    blocks = {b["heading"][:3]: b for b in book["sections"][0]["blocks"]}
    assert blocks["E04"]["closing"] == "0.00"  # owed and paid
    # Paid on 10 April, before the run's pay date (30 April): the payment comes first.
    net = line(run, "E04")["net"]
    assert [(r[0], r[6], r[7]) for r in blocks["E04"]["rows"]] == [
        ("2026-04-10", None, net), ("2026-04-30", net, None)]  # fmt: skip
    # Eleni's net pay is still owed: no payment covers her.
    assert Decimal(blocks["E01"]["closing"]) == -Decimal(line(run, "E01")["net"])
    assert len(blocks["E01"]["rows"]) == 1
