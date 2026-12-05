"""Payslips, the employee ledger and the monthly return figures (#299): shown and exported from
what the pay runs recorded, only posted entries in the ledger, nothing submitted."""

from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from fcp.core.db.rls import set_context
from fcp.modules.audit_log.models import AuditEvent

from ..ledger.conftest import books, join
from ..ledger.test_entries import act
from .test_runs import staff

pytestmark = pytest.mark.django_db
__all__ = ["books", "staff"]


@pytest.fixture
def paid(staff: dict[str, Any]) -> dict[str, Any]:
    """January posted and its net pay paid; February posted and not yet paid."""
    c, base = staff["client"], staff["base"]
    jan = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01"}).json()
    assert act(staff, jan["entry_id"], "post").status_code == 200
    pay = c.post_json(f"{base}/payroll/runs/{jan['id']}/payments",
                      {"kind": "NET", "bank_account_id": staff["bank"]["id"],
                       "paid_on": "2026-02-02"})  # fmt: skip
    assert pay.status_code == 201, pay.content
    net = next(p for p in pay.json()["payments"] if p["kind"] == "NET")
    assert act(staff, net["entry_id"], "post").status_code == 200
    feb = c.post_json(f"{base}/payroll/runs", {"month": "2026-02-01"}).json()
    assert act(staff, feb["entry_id"], "post").status_code == 200
    return {**staff, "jan": jan, "feb": feb}


def block(book: dict[str, Any], code: str) -> dict[str, Any]:
    return next(b for b in book["sections"][0]["blocks"] if b["heading"].startswith(code))


def test_the_employee_ledger(paid: dict[str, Any]) -> None:
    c, base = paid["client"], paid["base"]
    book = c.get(f"{base}/payroll/ledger?date_from=2026-01-01&date_to=2026-02-28").json()
    assert [col["kind"] for col in book["columns"]][-1] == "balance"
    eleni = block(book, "E01")
    assert eleni["opening"] == "0.00"
    # Owed in January, paid on 2 February, owed again for February.
    assert [(r[0], r[6], r[7]) for r in eleni["rows"]] == [
        ("2026-01-31", "2491.87", None), ("2026-02-02", None, "2491.87"),
        ("2026-02-28", eleni["rows"][2][6], None)]  # fmt: skip
    feb_net = Decimal(eleni["rows"][2][6])
    assert Decimal(eleni["closing"]) == -feb_net  # still owed (Cr)
    nikos = block(book, "E02")  # started in February
    assert len(nikos["rows"]) == 1
    assert "E03" not in {b["heading"][:3] for b in book["sections"][0]["blocks"]}

    later = c.get(f"{base}/payroll/ledger?date_from=2026-02-03&date_to=2026-12-31"
                  f"&subject_id={paid['eleni']['id']}").json()  # fmt: skip
    only = later["sections"][0]["blocks"]
    assert len(only) == 1
    assert only[0]["opening"] == "0.00"  # January owed and paid before the period
    assert Decimal(only[0]["closing"]) == -feb_net
    bad = c.get(f"{base}/payroll/ledger?date_from=2026-03-01&date_to=2026-02-01")
    assert bad.status_code == 422
    for fmt, start in (("pdf", b"%PDF"), ("xlsx", b"PK"), ("csv", b"")):
        got = c.get(f"{base}/payroll/ledger/export?date_from=2026-01-01&date_to=2026-02-28"
                    f"&format={fmt}&lang=el")  # fmt: skip
        assert got.status_code == 200, got.content
        assert got.content.startswith(start)
    csv = c.get(f"{base}/payroll/ledger/export?date_from=2026-01-01&date_to=2026-02-28"
                "&format=csv").content.decode()  # fmt: skip
    assert "2491.87" in csv


def test_a_draft_run_is_not_in_the_ledger(staff: dict[str, Any]) -> None:
    c, base = staff["client"], staff["base"]
    c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01"})
    book = c.get(f"{base}/payroll/ledger?date_from=2026-01-01&date_to=2026-12-31").json()
    assert book["sections"][0]["blocks"] == []


def test_the_monthly_figures(paid: dict[str, Any]) -> None:
    c, base = paid["client"], paid["base"]
    book = c.get(f"{base}/payroll/figures?month=2026-01-15").json()
    headers = [col["header"] for col in book["columns"]]
    row = dict(zip(headers, block(book, "Employees")["rows"][0], strict=True))
    assert (row["No."], row["Gross"], row["Insurable earnings"]) == ("E01", "3000.00", "3000.00")
    assert (row["SI employee"], row["SI employer"]) == ("264.00", "264.00")
    assert (row["GHS employee"], row["GHS employer"], row["PAYE"]) == ("79.50", "87.00", "164.63")
    assert (row["Social Cohesion"], row["Holiday Fund"]) == ("60.00", "240.00")
    note = book["sections"][0]["note"]
    assert "never submitted" in note
    assert "pending verification" in note
    feb = c.get(f"{base}/payroll/figures?month=2026-02-01").json()
    assert len(feb["sections"][0]["blocks"][0]["rows"]) == 2
    totals = feb["sections"][0]["blocks"][0]["totals"]
    # Eleni 3,000 x 8.8% and Nikos at the ceiling, 5,742 x 8.8%.
    assert totals[str(headers.index("SI employee"))] == "769.30"
    assert c.get(f"{base}/payroll/figures?month=2026-05-01").status_code == 404
    el = c.get(f"{base}/payroll/figures?month=2026-01-01&lang=el").json()
    assert "δεν υποβάλλονται" in el["sections"][0]["note"]
    for fmt in ("pdf", "xlsx", "csv"):
        got = c.get(f"{base}/payroll/figures/export?month=2026-01-01&format={fmt}")
        assert got.status_code == 200, got.content
    set_context(tenant_id=UUID(paid["ws"]["id"]))
    exported = AuditEvent.objects.filter(action="payroll.exported").values_list(
        "subject_id", flat=True)  # fmt: skip
    assert set(exported) == {"payroll_figures"}


def test_payslips(paid: dict[str, Any], make_user: Any, api_client: Any) -> None:
    c, base = paid["client"], paid["base"]
    url = f"{base}/payroll/runs/{paid['feb']['id']}/payslips"
    every = c.get(url)
    assert every.status_code == 200, every.content
    assert every["Content-Type"] == "application/pdf"
    assert every.content.startswith(b"%PDF")
    assert every["Content-Disposition"].endswith('payslips-2026-02.pdf"')
    one = c.get(f"{url}?employee_id={paid['nikos']['id']}&lang=el")
    assert one.status_code == 200
    assert one["Content-Disposition"].endswith('payslips-2026-02-E02.pdf"')
    gone = c.get(f"{url}?employee_id={paid['gone']['id']}")
    assert gone.status_code == 404
    viewer = join(c, paid["ws"]["slug"], make_user("viewer@example.test"), api_client,
                  "read_only")  # fmt: skip
    assert viewer.get(url).status_code == 403
    assert viewer.get(f"{base}/payroll/figures?month=2026-01-01").status_code == 403
    period = "date_from=2026-01-01&date_to=2026-01-31"
    assert viewer.get(f"{base}/payroll/ledger?{period}").status_code == 403
    set_context(tenant_id=UUID(paid["ws"]["id"]))
    assert AuditEvent.objects.filter(action="payroll.exported", subject_id="payslips").count() == 2
