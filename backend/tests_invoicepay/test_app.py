"""The Invoicing & Payroll app (ADR-0092): a company set up in one step, invoices to payment and
payroll to salaries paid, on a database with only the modules it installs."""

import io
import zipfile
from collections.abc import Callable
from datetime import timedelta
from typing import Any

import pytest
from django.apps import apps
from django.core.management import call_command
from django.db import connection
from django.utils import timezone

from fcp.core.api.route_check import permission_problems
from fcp.core.db.registry import GLOBAL_TABLES
from fcp.invoicepay.http import api
from fcp.modules.tenancy.models import WorkspaceDeletion
from fcp.modules.tenancy.permissions import is_known

pytestmark = pytest.mark.django_db
Company = dict[str, Any]


def issue(company: Company, *, price: str = "100.00", payment: str = "CREDIT") -> dict[str, Any]:
    """An issued invoice of one line at the standard VAT rate."""
    c, base, today = company["client"], company["base"], timezone.localdate()
    customers = c.get(f"{base}/counterparties").json()
    if not customers:
        customers = [c.post_json(f"{base}/counterparties", {
            "code": "C01", "name": "Demo Customer", "kind": "CUSTOMER"}).json()]  # fmt: skip
    vat = next(v for v in c.get(f"{base}/vat-codes").json() if v["code"] == "S19")
    draft = c.post_json(f"{base}/invoices", {
        "issue_date": today.isoformat(), "customer_id": customers[0]["id"], "payment": payment,
        "cash_account_id": company["accounts"]["1300"]["id"] if payment == "CASH" else None,
        "lines": [{"description": "Bread", "quantity": "1", "unit_price": price,
                   "vat_code_id": vat["id"],
                   "revenue_account_id": company["accounts"]["4000"]["id"]}]})  # fmt: skip
    assert draft.status_code == 201, draft.content
    issued = c.post_json(f"{base}/invoices/{draft.json()['id']}/approve", {})
    assert issued.status_code == 200, issued.content
    found: dict[str, Any] = issued.json()
    return found


def pay(company: Company, invoice: dict[str, Any], amount: str, **changes: Any) -> Any:
    body = {"bank_account_id": company["bank"]["id"], "amount": amount,
            "paid_on": timezone.localdate().isoformat()} | changes  # fmt: skip
    return company["client"].post_json(f"{company['base']}/invoices/{invoice['id']}/payments", body)


def balance(company: Company) -> dict[str, Any]:
    rows: list[dict[str, Any]] = company["client"].get(f"{company['base']}/invoice-balances").json()
    assert len(rows) == 1
    return rows[0]


def test_only_its_own_modules_and_every_table_is_isolated() -> None:
    labels = {a.label for a in apps.get_app_configs()}
    assert {"payroll", "invoicing", "ledger"} <= labels
    assert not labels & {"budgeting", "scenarios", "projections", "personal", "documents", "tax"}
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT relname FROM pg_class WHERE relnamespace = 'public'::regnamespace AND"
            " relkind = 'r' AND NOT (relrowsecurity AND relforcerowsecurity)"
        )
        unprotected = {row[0] for row in cursor.fetchall()}
    assert unprotected <= set(GLOBAL_TABLES)


def test_every_route_declares_a_permission() -> None:
    assert permission_problems(api, is_known) == []


def test_a_company_is_ready_in_one_step(company: Company) -> None:
    c, base = company["client"], company["base"]
    year = timezone.localdate().year
    starts = {y["start_date"] for y in c.get(f"{base}/fiscal-years").json()}
    assert starts == {f"{year}-01-01", f"{year + 1}-01-01"}
    settings = c.get(f"{base}/invoice-settings").json()
    assert (settings["vat_no"], settings["bank_name"]) == ("CY00000000X", "Demo Bank")
    assert c.get(f"/api/w/{company['slug']}/one-person").json()["active"] is True


def test_a_wrong_iban_creates_nothing(
    make_user: Callable[..., Any], api_client: Callable[..., Any]
) -> None:
    client = api_client(make_user())
    refused = client.post_json("/api/companies", {"name": "Demo", "iban": "CY00 1234"})
    assert refused.status_code == 422
    assert "iban" in refused.json()["errors"]
    assert client.get("/api/workspaces").json() == []


def test_an_invoice_is_paid_in_two_parts(company: Company) -> None:
    invoice = issue(company)
    assert invoice["number"].startswith("INV-")
    assert balance(company)["open"] == "119.00"
    first = pay(company, invoice, "19.00")
    assert (first.status_code, first.json()["status"]) == (201, "POSTED")
    assert (balance(company)["paid"], balance(company)["open"]) == ("19.00", "100.00")
    assert pay(company, invoice, "100.01").status_code == 422
    assert pay(company, invoice, "100.00").status_code == 201
    assert (balance(company)["paid"], balance(company)["open"]) == ("119.00", "0.00")
    assert pay(company, invoice, "0.01").status_code == 422


def test_a_payment_is_matched_to_its_own_invoice(company: Company) -> None:
    older, newer = issue(company, price="50.00"), issue(company)
    assert pay(company, newer, "119.00").status_code == 201
    rows = company["client"].get(f"{company['base']}/invoice-balances").json()
    owed = {r["number"]: r["open"] for r in rows}
    assert owed == {older["number"]: "59.50", newer["number"]: "0.00"}


def test_payment_dates_and_cash_invoices(company: Company) -> None:
    today = timezone.localdate()
    invoice = issue(company)
    for day in (today - timedelta(days=1), today + timedelta(days=1)):
        refused = pay(company, invoice, "1.00", paid_on=day.isoformat())
        assert "paid_on" in refused.json()["errors"]
    assert pay(company, issue(company, payment="CASH"), "1.00").status_code == 404


def test_payroll_from_employee_to_salaries_paid(company: Company) -> None:
    c, base = company["client"], company["base"]
    month = timezone.localdate().replace(day=1).isoformat()
    added = c.post_json(f"{base}/payroll/employees", {
        "code": "E01", "name": "Eleni Demo", "monthly_salary": "3000.00", "started_on": month,
        "iban": IBAN_EMPLOYEE})  # fmt: skip
    assert added.status_code == 201, added.content
    run = c.post_json(f"{base}/payroll/runs", {"month": month}).json()
    done = c.post_json(f"{base}/journal-entries/{run['entry_id']}/finish", {})
    assert (done.status_code, done.json()["status"]) == (200, "POSTED"), done.content
    assert c.post_json(f"{base}/journal-entries/{run['entry_id']}/finish", {}).status_code == 409
    paid = c.post_json(f"{base}/payroll/runs/{run['id']}/payments", {
        "kind": "NET", "bank_account_id": company["bank"]["id"],
        "paid_on": timezone.localdate().isoformat()})  # fmt: skip
    assert paid.status_code == 201, paid.content
    payment = paid.json()["payments"][0]
    assert c.post_json(
        f"{base}/journal-entries/{payment['entry_id']}/finish", {}
    ).json()["status"] == "POSTED"  # fmt: skip
    slips = c.get(f"{base}/payroll/runs/{run['id']}/payslips")
    assert slips.content.startswith(b"%PDF")


def test_with_two_people_the_preparer_cannot_finish_alone(
    company: Company, make_user: Callable[..., Any], api_client: Callable[..., Any]
) -> None:
    c, base, slug = company["client"], company["base"], company["slug"]
    invoice = issue(company)
    assert c.put_json(f"/api/w/{slug}/one-person", {"enabled": False}).status_code == 200
    second = make_user("second@example.test")
    token = c.post_json(f"/api/w/{slug}/invitations",
                        {"email": second.email, "role_key": "finance_manager"})  # fmt: skip
    assert token.status_code == 201, token.content
    other = api_client(second)
    assert other.post_json(
        "/api/invitations/accept", {"token": token.json()["token"]}
    ).status_code == 200  # fmt: skip

    recorded = pay(company, invoice, "119.00").json()
    assert recorded["status"] == "SUBMITTED"
    assert (balance(company)["open"], balance(company)["pending"]) == ("119.00", "119.00")
    assert pay(company, invoice, "1.00").status_code == 422  # already waiting
    path = f"{base}/journal-entries/{recorded['entry_id']}/finish"
    assert c.post_json(path, {}).status_code in (403, 409)
    assert other.post_json(path, {}).json()["status"] == "POSTED"
    assert (balance(company)["open"], balance(company)["pending"]) == ("0.00", "0.00")


def test_another_company_is_not_found(
    company: Company, make_user: Callable[..., Any], api_client: Callable[..., Any]
) -> None:
    stranger = api_client(make_user("stranger@example.test"))
    assert stranger.get(f"{company['base']}/invoice-balances").status_code == 404


def test_a_deleted_company_is_exported_and_then_erased(company: Company) -> None:
    c, slug = company["client"], company["slug"]
    issue(company)
    made = c.post_json(f"/api/w/{slug}/export", {})
    assert made.status_code == 200
    assert "tables/payroll_employee.jsonl" in zipfile.ZipFile(io.BytesIO(made.content)).namelist()
    c.post_json(f"/api/w/{slug}/deletion", {})
    confirmed = c.post_json(
        f"/api/w/{slug}/deletion/confirm", {"workspace_name": "Demo Bakery Ltd"}
    )
    assert confirmed.json()["status"] == "CONFIRMED", confirmed.content
    with connection.cursor() as cursor:  # in production every request is its own transaction
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute("SET CONSTRAINTS ALL DEFERRED")
    WorkspaceDeletion.objects.update(purge_after=timezone.now())
    out = io.StringIO()
    call_command("tenancy_purge_workspaces", stdout=out)
    assert "1 workspace(s) purged; 0 failed." in out.getvalue()
    assert c.get(f"/api/w/{slug}").status_code == 404


IBAN_EMPLOYEE = "CY17002001280000001200527600"
