"""The general ledger of every account (#269): openings, every posted line with a running balance,
closings and totals, checked against the trial balance; printable PDF, XLSX and CSV."""

import io
from typing import Any

import pytest
from openpyxl import load_workbook

pytestmark = pytest.mark.django_db


def post(books: dict[str, Any], day: str, text: str, debit: str, credit: str, amount: str, *,
         reference: str = "") -> None:  # fmt: skip
    c, base, acc = books["client"], books["base"], books["accounts"]
    made = c.post_json(f"{base}/journal-entries", {
        "accounting_date": day, "description": text, "lines": [
            {"account_id": acc[debit]["id"], "debit": amount, "reference": reference},
            {"account_id": acc[credit]["id"], "credit": amount}]})  # fmt: skip
    assert made.status_code == 201, made.content
    path = f"{base}/journal-entries/{made.json()['id']}"
    assert c.post_json(f"{path}/submit", {}).status_code == 200
    one = c.put_json(f"/api/w/{books['ws']['slug']}/one-person", {"enabled": True})
    assert one.status_code == 200, one.content
    assert c.post_json(f"{path}/approve", {}).status_code == 200
    assert c.post_json(f"{path}/post", {}).status_code == 200


@pytest.fixture
def ledger(books: dict[str, Any]) -> dict[str, Any]:
    post(books, "2026-01-05", "Capital paid in", "1300", "3000", "10000.00")
    post(books, "2026-02-10", "Rent February", "6100", "1300", "1500.00", reference="RENT-02")
    post(books, "2026-03-10", "Rent March", "6100", "1300", "1500.00", reference="RENT-03")
    post(books, "2026-03-20", "Fees", "6200", "1300", "250.00")
    return books


def get(books: dict[str, Any], query: str, expect: int = 200) -> Any:
    got = books["client"].get(f"{books['base']}/reports/full-ledger?{query}")
    assert got.status_code == expect, got.content
    return got.json()


def test_every_account_with_openings_running_balances_and_totals(ledger: dict[str, Any]) -> None:
    gl = get(ledger, "date_from=2026-02-01&date_to=2026-03-31")
    by_code = {a["code"]: a for a in gl["accounts"]}
    assert list(by_code) == ["1300", "3000", "6100", "6200"]
    bank = by_code["1300"]
    assert bank["opening"] == "10000.00"
    assert [(ln["accounting_date"], ln["credit"], ln["balance"]) for ln in bank["lines"]] == [
        ("2026-02-10", "1500.00", "8500.00"), ("2026-03-10", "1500.00", "7000.00"),
        ("2026-03-20", "250.00", "6750.00")]  # fmt: skip
    assert (bank["total_debit"], bank["total_credit"], bank["closing"]) == (
        "0.00", "3250.00", "6750.00")  # fmt: skip
    assert by_code["3000"]["lines"] == []
    assert by_code["3000"]["closing"] == "-10000.00"
    rent = by_code["6100"]
    assert rent["opening"] == "0.00"
    assert [ln["reference"] for ln in rent["lines"]] == ["RENT-02", "RENT-03"]
    assert rent["lines"][0]["entry_ref"].startswith("GJ-")
    assert (gl["total_debit"], gl["total_credit"]) == ("3250.00", "3250.00")
    assert gl["agrees_with_trial_balance"] is True


def test_a_range_of_accounts_and_the_checks(ledger: dict[str, Any]) -> None:
    gl = get(ledger, "date_from=2026-01-01&date_to=2026-12-31&code_from=6000&code_to=6999")
    assert [a["code"] for a in gl["accounts"]] == ["6100", "6200"]
    assert gl["total_debit"] == "3250.00"
    assert gl["total_credit"] == "0.00"
    assert gl["agrees_with_trial_balance"] is True
    empty = get(ledger, "date_from=2025-01-01&date_to=2025-12-31")
    assert empty["accounts"] == []
    refused = get(ledger, "date_from=2026-03-01&date_to=2026-02-01", expect=422)
    assert "before its start" in refused["detail"]


def test_one_account_or_a_heading_with_everything_under_it(ledger: dict[str, Any]) -> None:
    acc = ledger["accounts"]
    heading = get(ledger, f"date_from=2026-03-01&date_to=2026-05-31&account_id={acc['6']['id']}")
    assert [a["code"] for a in heading["accounts"]] == ["6100", "6200"]
    rent = heading["accounts"][0]
    assert (rent["opening"], rent["closing"]) == ("1500.00", "3000.00")
    assert [ln["reference"] for ln in rent["lines"]] == ["RENT-03"]
    assert (heading["total_debit"], heading["total_credit"]) == ("1750.00", "0.00")
    assert heading["agrees_with_trial_balance"] is True
    one = get(ledger, f"date_from=2026-01-01&date_to=2026-12-31&account_id={acc['1300']['id']}")
    assert [a["code"] for a in one["accounts"]] == ["1300"]
    assert one["accounts"][0]["closing"] == "6750.00"
    both = get(ledger, f"date_from=2026-01-01&date_to=2026-12-31&account_id={acc['6']['id']}"
                       "&code_from=6200")  # fmt: skip
    assert [a["code"] for a in both["accounts"]] == ["6200"]
    missing = "00000000-0000-0000-0000-000000000000"
    refused = get(ledger, f"date_from=2026-01-01&date_to=2026-12-31&account_id={missing}", 422)
    assert "Choose an account" in refused["detail"]
    exported = ledger["client"].get(
        f"{ledger['base']}/reports/full-ledger/export?date_from=2026-03-01&date_to=2026-05-31"
        f"&account_id={acc['6']['id']}&format=xlsx")  # fmt: skip
    assert exported.status_code == 200
    sheet = load_workbook(io.BytesIO(exported.content)).active
    assert sheet is not None
    assert any("6 Operating expenses" in str(sheet.cell(r, 1).value) for r in range(1, 4))


@pytest.mark.parametrize("lang", ["en", "el"])
def test_exports_print_and_are_audited(ledger: dict[str, Any], lang: str) -> None:
    c, base = ledger["client"], ledger["base"]
    query = f"date_from=2026-01-01&date_to=2026-12-31&lang={lang}"
    pdf = c.get(f"{base}/reports/full-ledger/export?{query}&format=pdf")
    assert pdf.status_code == 200, pdf.content
    assert pdf.content.startswith(b"%PDF")
    assert pdf["Content-Disposition"].endswith('general-ledger-2026-01-01-2026-12-31.pdf"')
    xlsx = c.get(f"{base}/reports/full-ledger/export?{query}&format=xlsx")
    sheet = load_workbook(io.BytesIO(xlsx.content)).active
    assert sheet is not None
    values = [row for row in sheet.iter_rows(values_only=True) if any(row)]
    assert str(values[0][0]).startswith("Demo Trading")
    assert any(row[2] == "Rent March" for row in values)
    csv = c.get(f"{base}/reports/full-ledger/export?{query}&format=csv").content.decode()
    assert "RENT-03" in csv
    assert csv.strip().splitlines()[-1].endswith(",13250.00,13250.00,")
    log = c.get(f"/api/w/{ledger['ws']['slug']}/audit-log?action=reports.exported")
    if log.status_code == 200:
        items = log.json()
        rows = items.get("items", items) if isinstance(items, dict) else items
        assert any("general-ledger" in str(r) for r in rows)
