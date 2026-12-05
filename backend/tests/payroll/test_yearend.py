"""Year end (#303): the annual figures and certificates add up the year's live pay runs as
recorded; a voided run is left out, an unposted month is named, nothing is submitted."""

from decimal import Decimal
from typing import Any
from uuid import UUID

import pytest

from fcp.core.db.rls import set_context
from fcp.modules.audit_log.models import AuditEvent

from ..ledger.conftest import books, join
from ..ledger.test_entries import act
from .test_reports import paid
from .test_runs import staff

pytestmark = pytest.mark.django_db
__all__ = ["books", "paid", "staff"]


@pytest.fixture
def year(paid: dict[str, Any]) -> dict[str, Any]:
    """January and February posted, March a draft, April voided."""
    c, base = paid["client"], paid["base"]
    march = c.post_json(f"{base}/payroll/runs", {"month": "2026-03-01"}).json()
    april = c.post_json(f"{base}/payroll/runs", {"month": "2026-04-01"}).json()
    assert act(paid, april["entry_id"], "void").status_code == 200
    return {**paid, "march": march}


def rows(book: dict[str, Any], section: int) -> list[dict[str, Any]]:
    headers = [col["header"] for col in book["columns"]]
    block = book["sections"][section]["blocks"][0]
    return [dict(zip(headers, r, strict=True)) for r in block["rows"]]


def test_the_annual_figures(year: dict[str, Any]) -> None:
    c, base = year["client"], year["base"]
    book = c.get(f"{base}/payroll/annual?year=2026").json()
    headers = [col["header"] for col in book["columns"]]
    assert headers[4] == "Months"
    eleni, nikos = rows(book, 0)
    assert (eleni["No."], eleni["Months"], eleni["Gross"]) == ("E01", "3", "9000.00")
    assert (eleni["SI employee"], eleni["GHS employee"]) == ("792.00", "238.50")
    assert (nikos["No."], nikos["Months"]) == ("E02", "2")  # started in February
    months = rows(book, 1)
    assert [m["No."] for m in months] == ["01/2026", "02/2026", "03/2026"]  # April voided
    assert [m["Months"] for m in months] == ["1", "2", "2"]  # employees paid that month
    # Per employee and per month add up to the same totals.
    by_employee = book["sections"][0]["blocks"][0]["totals"]
    by_month = book["sections"][1]["blocks"][0]["totals"]
    assert by_employee == by_month
    assert Decimal(by_employee[str(headers.index("Gross"))]) == sum(
        Decimal(r["Gross"]) for r in months)  # fmt: skip
    note = book["sections"][0]["note"]
    assert "2 of 3 posted" in note
    assert "Months not yet posted: 03/2026." in note
    for text in ("never submitted", "pending verification", "TD7", "TD63"):
        assert text in note
    el = c.get(f"{base}/payroll/annual?year=2026&lang=el").json()
    assert "δεν υποβάλλονται ποτέ" in el["sections"][0]["note"]
    assert c.get(f"{base}/payroll/annual?year=2025").status_code == 404
    assert c.get(f"{base}/payroll/annual?year=1999").status_code == 422
    for fmt, start in (("pdf", b"%PDF"), ("xlsx", b"PK"), ("csv", b"")):
        got = c.get(f"{base}/payroll/annual/export?year=2026&format={fmt}&lang=el")
        assert got.status_code == 200, got.content
        assert got.content.startswith(start)
        assert got["Content-Disposition"].endswith(f'payroll-annual-2026.{fmt}"')


def test_the_annual_certificates(year: dict[str, Any], make_user: Any, api_client: Any) -> None:
    c, base = year["client"], year["base"]
    every = c.get(f"{base}/payroll/certificates?year=2026")
    assert every.status_code == 200, every.content
    assert every["Content-Type"] == "application/pdf"
    assert every.content.startswith(b"%PDF")
    assert every["Content-Disposition"].endswith('certificates-2026.pdf"')
    one = c.get(f"{base}/payroll/certificates?year=2026&employee_id={year['nikos']['id']}&lang=el")
    assert one.status_code == 200
    assert one["Content-Disposition"].endswith('certificates-2026-E02.pdf"')
    gone = c.get(f"{base}/payroll/certificates?year=2026&employee_id={year['gone']['id']}")
    assert gone.status_code == 404
    assert c.get(f"{base}/payroll/certificates?year=2025").status_code == 404
    viewer = join(c, year["ws"]["slug"], make_user("viewer@example.test"), api_client,
                  "read_only")  # fmt: skip
    assert viewer.get(f"{base}/payroll/certificates?year=2026").status_code == 403
    assert viewer.get(f"{base}/payroll/annual?year=2026").status_code == 403
    set_context(tenant_id=UUID(year["ws"]["id"]))
    exported = AuditEvent.objects.filter(action="payroll.exported",
                                         subject_id="payroll_certificates")  # fmt: skip
    assert [e.changes["employee"] for e in exported.order_by("occurred_at")] == [
        "all", year["nikos"]["id"]]  # fmt: skip


def test_a_certificate_adds_up_the_year(year: dict[str, Any]) -> None:
    from fcp.modules.payroll import yearend  # noqa: PLC0415 (the module under test)

    set_context(tenant_id=UUID(year["ws"]["id"]))
    views = yearend.year_views(None, UUID(year["entity"]["id"]), 2026)  # type: ignore[arg-type]
    (eleni,) = yearend.certificates(views, UUID(year["eleni"]["id"]))
    assert len(eleni.months) == 3
    assert [f"{m:%m}" for m in eleni.unposted] == ["03"]
    assert eleni.earnings["salary"] == eleni.gross == Decimal("9000.00")
    assert eleni.deductions["SI"] == Decimal("792.00")
    assert eleni.gross - sum(eleni.deductions.values(), eleni.paye) == eleni.net
    assert not eleni.verified
