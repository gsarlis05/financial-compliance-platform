"""The ledgers (#292): customer, vendor, bank account, VAT entries and fixed asset, for a period
(opening balance, lines with a running balance, closing balance) or for one posting of Posted
journals, to view, print (PDF) or export (XLSX, CSV)."""

from typing import Any

import pytest

from .test_journal import acc, line, party, save, send
from .test_journal_bc_line import bank

pytestmark = pytest.mark.django_db
S19 = "CY:S19:open"


def post_all(books: dict[str, Any], lines: list[dict[str, Any]]) -> list[str]:
    save(books, lines)
    ids = [str(e["id"]) for e in send(books)["entries"]]
    c = books["client"]
    one = c.put_json(f"/api/w/{books['ws']['slug']}/one-person", {"enabled": True})
    assert one.status_code == 200
    for entry_id in ids:
        path = f"{books['base']}/journal-entries/{entry_id}"
        assert c.post_json(f"{path}/approve", {}).status_code == 200
        assert c.post_json(f"{path}/post", {}).status_code == 200
    return ids


def ledger(books: dict[str, Any], kind: str, query: str, expect: int = 200) -> Any:
    got = books["client"].get(f"{books['base']}/ledgers/{kind}?{query}")
    assert got.status_code == expect, got.content
    return got.json()


YEAR = "date_from=2026-01-01&date_to=2026-12-31"


def test_customer_ledger_with_opening_running_and_closing_balance(books: dict[str, Any]) -> None:
    cust = party(books, "C01", "CUSTOMER")
    main = bank(books)
    post_all(books, [
        line(accounting_date="2026-02-10", document_no="S-1", description="Beans sold",
             external_document_no="PO-7", account_kind="CUSTOMER", account_ref=cust,
             balancing_kind="ACCOUNT", balancing_ref=acc(books, "4000"), value="300.00"),
        line(accounting_date="2026-03-10", document_no="R-1", description="Paid",
             account_kind="BANK", account_ref=main, balancing_kind="CUSTOMER",
             balancing_ref=cust, value="200.00"),
    ])  # fmt: skip
    march = ledger(books, "customer", f"date_from=2026-03-01&date_to=2026-03-31&subject_id={cust}")
    assert march["title"] == "Customer ledger"
    assert "C01" in march["scope"]
    [block] = march["sections"][0]["blocks"]
    assert block["heading"].startswith("C01")
    assert (block["opening"], block["closing"]) == ("300.00", "100.00")
    [row] = block["rows"]
    assert row[0] == "2026-03-10"
    assert row[7:] == ["200.00", "100.00"]  # credit, balance
    year = ledger(books, "customer", YEAR)
    [block] = year["sections"][0]["blocks"]
    assert [r[3] for r in block["rows"]] == ["PO-7", ""]  # external doc. no.
    assert block["totals"] == {"6": "300.00", "7": "200.00"}
    assert ledger(books, "vendor", YEAR)["sections"][0]["blocks"] == []


def test_bank_ledger_and_vat_entries(books: dict[str, Any]) -> None:
    main = bank(books, "Current account")
    post_all(books, [
        line(document_no="P-1", description="Cups", account_kind="ACCOUNT",
             account_ref=acc(books, "6100"), vat_code_id=S19, balancing_kind="BANK",
             balancing_ref=main, value="119.00"),
        line(document_no="F-1", description="Fee", account_kind="ACCOUNT",
             account_ref=acc(books, "6200"), balancing_kind="BANK", balancing_ref=main,
             value="20.00"),
    ])  # fmt: skip
    got = ledger(books, "bank", YEAR)
    recorded, statement = got["sections"]
    [block] = recorded["blocks"]
    assert block["heading"] == "Current account"
    assert [(r[4], r[6], r[7]) for r in block["rows"]] == [
        ("Cups", "119.00", "-119.00"),
        ("Fee", "20.00", "-139.00"),
    ]
    assert block["closing"] == "-139.00"
    assert statement["title"] == "In the bank statement, not yet in the books"

    vat = ledger(books, "vat", YEAR)
    [block] = vat["sections"][0]["blocks"]
    assert block["heading"].startswith("S19")
    [row] = block["rows"]
    assert row[6:] == ["Purchase", "100.00", "19.00"]
    assert block["totals"] == {"7": "100.00", "8": "19.00"}


def test_one_posting_in_the_general_ledger_and_a_ledger(books: dict[str, Any]) -> None:
    c, base = books["client"], books["base"]
    cust = party(books, "C01", "CUSTOMER")
    post_all(books, [line(description="Old sale", account_kind="CUSTOMER", account_ref=cust,
                          balancing_kind="ACCOUNT", balancing_ref=acc(books, "4000"),
                          value="50.00")])  # fmt: skip
    post_all(books, [line(description="New sale", account_kind="CUSTOMER", account_ref=cust,
                          balancing_kind="ACCOUNT", balancing_ref=acc(books, "4000"),
                          value="70.00")])  # fmt: skip
    newest = c.get(f"{base}/posted-journals").json()[0]
    got = ledger(books, "customer", f"posting={newest['key']}")
    [block] = got["sections"][0]["blocks"]
    assert (block["opening"], block["closing"]) == (None, None)
    assert [r[4] for r in block["rows"]] == ["New sale"]
    assert got["scope"].endswith(f"Posted journal {newest['no']}")
    gl = c.get(f"{base}/reports/full-ledger?{YEAR}&posting={newest['key']}").json()
    assert sorted((a["code"], a["total_debit"], a["total_credit"]) for a in gl["accounts"])[-1] == (
        "4000", "0.00", "70.00",
    )  # fmt: skip
    assert gl["agrees_with_trial_balance"] is True
    assert all(a["opening"] == "0.00" for a in gl["accounts"])


FORMATS = [("pdf", "application/pdf"), ("xlsx", "spreadsheetml"), ("csv", "text/csv")]


@pytest.mark.parametrize(("fmt", "kind"), FORMATS)
def test_every_ledger_prints_and_exports(books: dict[str, Any], fmt: str, kind: str) -> None:
    cust = party(books, "C01", "CUSTOMER")
    post_all(books, [line(description="Sale", account_kind="CUSTOMER", account_ref=cust,
                          balancing_kind="ACCOUNT", balancing_ref=acc(books, "4000"),
                          vat_code_id=S19, value="119.00")])  # fmt: skip
    for ledger_kind in ("customer", "vendor", "bank", "vat", "fixed-asset"):
        for lang in ("en", "el"):
            got = books["client"].get(
                f"{books['base']}/ledgers/{ledger_kind}/export?{YEAR}&format={fmt}&lang={lang}"
            )
            assert got.status_code == 200, got.content
            assert kind in got["Content-Type"]
            assert f"{ledger_kind}-ledger-2026-01-01-2026-12-31.{fmt}" in got["Content-Disposition"]


def test_a_period_is_needed_and_the_kind_must_exist(books: dict[str, Any]) -> None:
    ledger(books, "customer", "", expect=422)
    ledger(books, "maintenance", YEAR, expect=404)
    ledger(books, "customer", "date_from=2026-02-01&date_to=2026-01-01", expect=422)
    ledger(books, "customer", f"{YEAR}&subject_id=not-a-customer", expect=422)


def test_a_ledger_too_long_to_print_is_refused(
    books: dict[str, Any], monkeypatch: pytest.MonkeyPatch
) -> None:
    from fcp.modules.ledger import subledgers  # noqa: PLC0415

    cust = party(books, "C01", "CUSTOMER")
    post_all(books, [line(description=f"Sale {n}", account_kind="CUSTOMER", account_ref=cust,
                          balancing_kind="ACCOUNT", balancing_ref=acc(books, "4000"),
                          value="10.00") for n in (1, 2)])  # fmt: skip
    monkeypatch.setattr(subledgers, "MAX_LINES", 2)
    assert len(ledger(books, "customer", YEAR)["sections"][0]["blocks"][0]["rows"]) == 2
    monkeypatch.setattr(subledgers, "MAX_LINES", 1)
    got = ledger(books, "customer", YEAR, expect=422)
    assert "more than 1 lines" in str(got)
