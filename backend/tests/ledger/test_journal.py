"""The general journal (#263): one line is one entry; amount or net typed, VAT worked out; lines
kept as drafts per person, then sent for approval together, all or none."""

from decimal import Decimal
from typing import Any

import pytest

from fcp.modules.ledger.journal import split

from .conftest import Make, join

pytestmark = pytest.mark.django_db
S19, Z0 = "CY:S19:open", "CY:Z0:open"
D = Decimal


@pytest.mark.parametrize(
    ("value", "typed", "rate", "expected"),
    [
        ("119.00", "AMOUNT", "0.19", ("119.00", "100.00", "19.00")),
        ("100.00", "NET", "0.19", ("119.00", "100.00", "19.00")),
        ("10.00", "AMOUNT", "0.19", ("10.00", "8.40", "1.60")),
        ("8.41", "NET", "0.19", ("10.01", "8.41", "1.60")),
        ("-119.00", "AMOUNT", "0.19", ("-119.00", "-100.00", "-19.00")),
        ("-100.00", "NET", "0.09", ("-109.00", "-100.00", "-9.00")),
        ("250.00", "AMOUNT", None, ("250.00", "250.00", "0.00")),
        ("250.00", "NET", "0", ("250.00", "250.00", "0.00")),
    ],
)
def test_split_keeps_the_typed_figure_and_balances(
    value: str, typed: str, rate: str | None, expected: tuple[str, str, str]
) -> None:
    got = split(D(value), typed, D(rate) if rate is not None else None)
    assert (f"{got.amount:.2f}", f"{got.net:.2f}", f"{got.vat:.2f}") == expected
    assert got.amount == got.net + got.vat


def party(books: dict[str, Any], code: str, kind: str) -> str:
    body = {"code": code, "name": f"{code} Ltd", "kind": kind}
    made = books["client"].post_json(f"{books['base']}/counterparties", body)
    assert made.status_code == 201, made.content
    return str(made.json()["id"])


def acc(books: dict[str, Any], code: str) -> str:
    return str(books["accounts"][code]["id"])


def line(**kw: Any) -> dict[str, Any]:
    return {"accounting_date": "2026-03-10", "document_no": "JNL-0001", "typed": "AMOUNT", **kw}


def save(books: dict[str, Any], lines: list[dict[str, Any]], expect: int = 200) -> Any:
    got = books["client"].put_json(f"{books['base']}/journal", {"lines": lines})
    assert got.status_code == expect, got.content
    return got.json()


def send(books: dict[str, Any], expect: int = 200) -> Any:
    got = books["client"].post_json(f"{books['base']}/journal/send", {})
    assert got.status_code == expect, got.content
    return got.json()


def entry_lines(books: dict[str, Any], entry_id: str) -> tuple[str, list[tuple[Any, ...]]]:
    got = books["client"].get(f"{books['base']}/journal-entries/{entry_id}").json()
    codes = {a["id"]: code for code, a in books["accounts"].items()}
    return got["status"], [(codes[ln["account_id"]], ln["debit"], ln["credit"], ln["vat_code_id"],
                            bool(ln["counterparty_id"]), ln["reference"])
                           for ln in got["lines"]]  # fmt: skip


def test_lines_are_kept_per_person_with_their_figures(
    books: dict[str, Any], make_user: Make, api_client: Make
) -> None:
    c, base = books["client"], books["base"]
    assert c.get(f"{base}/journal").json()["lines"] == []
    kept = save(books, [
        line(account_kind="ACCOUNT", account_ref=acc(books, "6200"), vat_code_id=S19,
             value="119.00", balancing_kind="ACCOUNT", balancing_ref=acc(books, "1300")),
        line(document_no="JNL-0002", typed="NET", value="100.00", vat_code_id=S19),
        line(document_no="", description="unfinished"),
    ])  # fmt: skip
    rows = kept["lines"]
    figures = [(r["amount"], r["net"], r["vat"]) for r in rows]
    assert figures == [("119.00", "100.00", "19.00"), ("119.00", "100.00", "19.00"),
                       (None, None, None)]  # fmt: skip
    assert (kept["total_amount"], kept["total_net"], kept["total_vat"]) == (
        "238.00", "200.00", "38.00")  # fmt: skip
    assert rows[2]["description"] == "unfinished"
    assert c.get(f"{base}/journal").json() == kept

    colleague = join(c, books["ws"]["slug"], make_user("acc@example.test"), api_client,
                     "accountant")  # fmt: skip
    assert colleague.get(f"{base}/journal").json()["lines"] == []
    assert save(books, [])["lines"] == []


def test_a_purchase_from_the_bank_and_a_sale_to_a_customer(books: dict[str, Any]) -> None:
    customer = party(books, "C01", "CUSTOMER")
    save(books, [
        line(account_kind="ACCOUNT", account_ref=acc(books, "6200"), vat_code_id=S19,
             value="119.00", balancing_kind="ACCOUNT", balancing_ref=acc(books, "1300"),
             description="Advice"),
        line(document_no="INV-7", account_kind="CUSTOMER", account_ref=customer, typed="NET",
             value="1000.00", vat_code_id=S19, balancing_kind="ACCOUNT",
             balancing_ref=acc(books, "4000")),
    ])  # fmt: skip
    sent = send(books)["entries"]
    assert [(e["description"], e["amount"]) for e in sent] == [
        ("JNL-0001 · Advice", "119.00"), ("INV-7", "1190.00")]  # fmt: skip
    status, lines = entry_lines(books, sent[0]["id"])
    assert status == "SUBMITTED"
    assert sorted(lines) == sorted([
        ("6200", "100.00", "0.00", S19, False, "JNL-0001"),
        ("1220", "19.00", "0.00", S19, False, "JNL-0001"),
        ("1300", "0.00", "119.00", None, False, "JNL-0001")])  # fmt: skip
    _, lines = entry_lines(books, sent[1]["id"])
    assert sorted(lines) == sorted([
        ("1200", "1190.00", "0.00", None, True, "INV-7"),
        ("4000", "0.00", "1000.00", S19, False, "INV-7"),
        ("2120", "0.00", "190.00", S19, False, "INV-7")])  # fmt: skip
    assert books["client"].get(f"{books['base']}/journal").json()["lines"] == []


def test_a_negative_amount_credits_the_account(books: dict[str, Any]) -> None:
    supplier = party(books, "S01", "SUPPLIER")
    save(books, [
        line(account_kind="ACCOUNT", account_ref=acc(books, "1300"), value="-50.00",
             balancing_kind="ACCOUNT", balancing_ref=acc(books, "7010")),
        line(account_kind="ACCOUNT", account_ref=acc(books, "1010"), value="2380.00",
             vat_code_id=S19, balancing_kind="SUPPLIER", balancing_ref=supplier),
        line(account_kind="ACCOUNT", account_ref=acc(books, "4000"), value="-80.00",
             vat_code_id=Z0, balancing_kind="ACCOUNT", balancing_ref=acc(books, "1300")),
    ])  # fmt: skip
    sent = send(books)["entries"]
    _, fees = entry_lines(books, sent[0]["id"])
    assert sorted(fees) == sorted([("1300", "0.00", "50.00", None, False, "JNL-0001"),
                                   ("7010", "50.00", "0.00", None, False, "JNL-0001")])  # fmt: skip
    _, asset = entry_lines(books, sent[1]["id"])
    assert sorted(asset) == sorted([
        ("1010", "2000.00", "0.00", S19, False, "JNL-0001"),
        ("1220", "380.00", "0.00", S19, False, "JNL-0001"),
        ("2100", "0.00", "2380.00", None, True, "JNL-0001")])  # fmt: skip
    _, zero = entry_lines(books, sent[2]["id"])
    assert sorted(zero) == sorted([("4000", "0.00", "80.00", Z0, False, "JNL-0001"),
                                   ("1300", "80.00", "0.00", None, False, "JNL-0001")])  # fmt: skip


def test_problems_are_reported_per_line_and_nothing_is_sent(books: dict[str, Any]) -> None:
    good = line(account_kind="ACCOUNT", account_ref=acc(books, "6100"), value="10.00",
                balancing_kind="ACCOUNT", balancing_ref=acc(books, "1300"))  # fmt: skip
    save(books, [
        good,
        line(account_kind="ACCOUNT", account_ref=acc(books, "6100"), value="10.00"),
        line(account_kind="ACCOUNT", account_ref=acc(books, "1300"), value="10.00",
             balancing_kind="ACCOUNT", balancing_ref=acc(books, "1300")),
        line(account_kind="ACCOUNT", account_ref=acc(books, "6100"), value="10.00",
             vat_code_id="CY:RCEU19:open", balancing_kind="ACCOUNT",
             balancing_ref=acc(books, "1300")),
        line(account_kind="ACCOUNT", account_ref=acc(books, "1200"), value="10.00",
             balancing_kind="ACCOUNT", balancing_ref=acc(books, "1300")),
        line(account_kind="ACCOUNT", account_ref=acc(books, "6100"),
             balancing_kind="ACCOUNT", balancing_ref=acc(books, "1300")),
    ])  # fmt: skip
    refused = send(books, 422)
    errors = refused["errors"]
    assert set(errors) == {"lines.1", "lines.2", "lines.3", "lines.4", "lines.5"}
    assert "balancing account: choose an account" in errors["lines.1"]
    assert "the account and the balancing account are the same" in errors["lines.2"]
    assert any("needs New entry" in p for p in errors["lines.3"])
    assert any("for customers or suppliers" in p for p in errors["lines.4"])
    assert "enter an amount" in errors["lines.5"]
    assert refused["detail"].startswith("Line 2:")
    assert len(books["client"].get(f"{books['base']}/journal").json()["lines"]) == 6
    listed = books["client"].get(f"{books['base']}/journal-entries").json()
    assert listed == [] or listed.get("items", listed) == []


def test_a_line_outside_the_periods_stops_the_whole_send(books: dict[str, Any]) -> None:
    ok = line(account_kind="ACCOUNT", account_ref=acc(books, "6100"), value="10.00",
              balancing_kind="ACCOUNT", balancing_ref=acc(books, "1300"))  # fmt: skip
    save(books, [ok, {**ok, "accounting_date": "2031-01-10"}])
    refused = send(books, 422)
    assert set(refused["errors"]) == {"lines.1"}
    assert refused["detail"].startswith("Line 2:")
    assert len(books["client"].get(f"{books['base']}/journal").json()["lines"]) == 2
    assert send(books, 422)["errors"] == refused["errors"]
    save(books, [])
    assert "no lines" in send(books, 422)["detail"]
