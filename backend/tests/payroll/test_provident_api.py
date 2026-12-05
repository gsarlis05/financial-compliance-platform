"""Provident fund, benefits in kind and personal deductions through the API (#305): the fund is
a line of the run paid on its own, contributions leave it out, benefits are taxed but not paid,
and the year's personal deductions are declared per employee, audited and lower PAYE."""

from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from fcp.core.db.rls import set_context
from fcp.modules.audit_log.models import AuditEvent

from ..ledger.conftest import books, join
from ..ledger.test_closing import no_approval
from ..ledger.test_entries import act
from .test_employees import body

pytestmark = pytest.mark.django_db
__all__ = ["books"]


@pytest.fixture
def fund(books: dict[str, Any]) -> dict[str, Any]:
    no_approval(books)
    c, base = books["client"], books["base"]
    made = c.post_json(f"{base}/payroll/employees",
                       body(provident_employee_rate="0.05", provident_employer_rate="0.06",
                            benefits_in_kind="500.00"))  # fmt: skip
    assert made.status_code == 201, made.content
    bank = c.post_json(f"{base}/bank-accounts",
                       {"ledger_account_id": books["accounts"]["1300"]["id"],
                        "name": "Current account"}).json()  # fmt: skip
    return {**books, "eleni": made.json(), "bank": bank}


def test_the_employee_keeps_fund_rates_and_benefits(fund: dict[str, Any]) -> None:
    e = fund["eleni"]
    assert (e["provident_employee_rate"], e["provident_employer_rate"]) == ("0.05", "0.06")
    assert e["benefits_in_kind"] == "500.00"
    c, base = fund["client"], fund["base"]
    bad = c.post_json(f"{base}/payroll/employees",
                      body(code="E09", provident_employee_rate="1.5"))  # fmt: skip
    assert bad.status_code == 422


def test_personal_deductions_are_declared_per_year(fund: dict[str, Any], make_user: Any,
                                                   api_client: Any) -> None:  # fmt: skip
    c, base = fund["client"], fund["base"]
    url = f"{base}/payroll/employees/{fund['eleni']['id']}/deductions"
    assert c.get(f"{url}?year=2026").json() == {"year": 2026, "items": [], "total": "0.00"}
    items = [{"kind": "CHILDREN", "amount": "1000.00", "note": "two children"},
             {"kind": "RENT", "amount": "2000.00"}]  # fmt: skip
    put = c.put_json(f"{url}?year=2026", {"items": items})
    assert put.status_code == 200, put.content
    assert (put.json()["total"], len(put.json()["items"])) == ("3000.00", 2)
    # Replaced as a whole; another year is separate.
    again = c.put_json(f"{url}?year=2026", {"items": items[1:]}).json()
    assert [i["kind"] for i in again["items"]] == ["RENT"]
    assert c.get(f"{url}?year=2025").json()["items"] == []
    # One of each kind, amounts above zero, known kinds only.
    twice = c.put_json(f"{url}?year=2026", {"items": [items[1], items[1]]})
    assert twice.status_code == 422
    yacht = {"items": [{"kind": "YACHT", "amount": "1.00"}]}
    assert c.put_json(f"{url}?year=2026", yacht).status_code == 422
    # A zero amount is left out (a blank row in the form), the same as not declaring it.
    zero = c.put_json(f"{url}?year=2026", {"items": [{**items[1], "amount": "0.00"}]})
    assert (zero.status_code, zero.json()["items"]) == (200, [])
    assert c.put_json(f"{url}?year=2026", {"items": items[1:]}).status_code == 200
    viewer = join(c, fund["ws"]["slug"], make_user("viewer@example.test"), api_client,
                  "read_only")  # fmt: skip
    assert viewer.put_json(f"{url}?year=2026", {"items": []}).status_code == 403
    set_context(tenant_id=UUID(fund["ws"]["id"]))
    # Each change is audited; the same declaration again is not a change.
    c.put_json(f"{url}?year=2026", {"items": items[1:]})
    assert AuditEvent.objects.filter(action__endswith="deductions.set").count() == 4

    # They lower the year's tax: the month's PAYE is less with them.
    month = f"{base}/payroll/employees/{fund['eleni']['id']}/month?month=2026-01-01"
    with_rent = c.get(month).json()
    assert with_rent["annual_deductions"] == "2000.00"
    c.put_json(f"{url}?year=2026", {"items": []})
    without = c.get(month).json()
    assert Decimal(with_rent["paye"]) < Decimal(without["paye"])


def test_the_fund_is_paid_on_its_own(fund: dict[str, Any]) -> None:
    c, base = fund["client"], fund["base"]
    made = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01"})
    assert made.status_code == 201, made.content
    run = made.json()
    [ln] = run["lines"]
    pf = {(x["payer"], x["amount"]) for x in ln["contributions"] if x["code"] == "PF"}
    assert pf == {("EMPLOYEE", "150.00"), ("EMPLOYER", "180.00")}
    assert (ln["gross"], ln["benefits"]) == ("3000.00", "500.00")
    # Taxable: 3,000 + 500 benefits - SI 264 - GHS 79.50 - fund 150.
    assert ln["taxable"] == "3006.50"
    assert Decimal(ln["net"]) == (Decimal("3000") - Decimal("264.00") - Decimal("79.50")
                                  - Decimal("150.00") - Decimal(ln["paye"]))  # fmt: skip
    assert act(fund, run["entry_id"], "post").status_code == 200

    url = f"{base}/payroll/runs/{run['id']}/payments"
    pay = {"bank_account_id": fund["bank"]["id"], "paid_on": "2026-02-10"}
    contrib = c.post_json(url, {**pay, "kind": "CONTRIBUTIONS"})
    assert contrib.status_code == 201, contrib.content
    amount = next(p["amount"] for p in contrib.json()["payments"]
                  if p["kind"] == "CONTRIBUTIONS")  # fmt: skip
    assert amount == "1045.50"  # SI, GHS and the employer's levies; not the fund
    provident = c.post_json(url, {**pay, "kind": "PROVIDENT"})
    assert provident.status_code == 201, provident.content
    p = next(p for p in provident.json()["payments"] if p["kind"] == "PROVIDENT")
    assert p["amount"] == "330.00"
    entry = c.get(f"{base}/journal-entries/{p['entry_id']}").json()
    assert "provident fund contributions" in entry["description"]
    assert any(ln["reference"] == "PAYROLL-PF" for ln in entry["lines"])
    assert c.post_json(url, {**pay, "kind": "PROVIDENT"}).status_code == 409

    slips = c.get(f"{base}/payroll/runs/{run['id']}/payslips?lang=el")
    assert slips.status_code == 200
    assert slips.content.startswith(b"%PDF")
    certs = c.get(f"{base}/payroll/certificates?year=2026")
    assert certs.status_code == 200, certs.content
