"""The journal line like the owner's accounting system (#287): Bank as a kind of account (a bank
account of the Bank screen, posted to its ledger account), the other party's document number on
the entry lines and in the general ledger, and suggestions of numbers used before."""

from typing import Any

import pytest

from .test_journal import acc, line, party, save, send

pytestmark = pytest.mark.django_db


def bank(books: dict[str, Any], name: str = "Main account") -> str:
    made = books["client"].post_json(
        f"{books['base']}/bank-accounts",
        {"ledger_account_id": acc(books, "1300"), "name": name},
    )
    assert made.status_code == 201, made.content
    return str(made.json()["id"])


def test_a_supplier_paid_from_a_bank_account_with_the_suppliers_number(
    books: dict[str, Any],
) -> None:
    c, base = books["client"], books["base"]
    supplier = party(books, "S01", "SUPPLIER")
    main = bank(books)
    kept = save(books, [line(
        description="Coffee beans", external_document_no="MGC-26-0101",
        account_kind="SUPPLIER", account_ref=supplier,
        balancing_kind="BANK", balancing_ref=main, value="500.00",
    )])  # fmt: skip
    assert kept["lines"][0]["external_document_no"] == "MGC-26-0101"
    assert kept["lines"][0]["balancing_kind"] == "BANK"
    entry_id = send(books)["entries"][0]["id"]
    entry = c.get(f"{base}/journal-entries/{entry_id}").json()
    codes = {a["id"]: code for code, a in books["accounts"].items()}
    got = sorted((codes[ln["account_id"]], ln["debit"], ln["credit"], ln["external_document_no"])
                 for ln in entry["lines"])  # fmt: skip
    payable = next(code for code, a in books["accounts"].items()
                   if a["control_type"] == "PAYABLE")  # fmt: skip
    assert got == sorted([(payable, "500.00", "0.00", "MGC-26-0101"),
                          ("1300", "0.00", "500.00", "MGC-26-0101")])  # fmt: skip


def test_bank_must_be_registered_on_the_bank_screen(books: dict[str, Any]) -> None:
    save(books, [line(
        account_kind="ACCOUNT", account_ref=acc(books, "6100"),
        balancing_kind="BANK", balancing_ref=acc(books, "1300"), value="10.00",
    )])  # fmt: skip
    refused = send(books, expect=422)
    assert "registered on the Bank screen" in refused["detail"]


def test_the_number_is_in_the_general_ledger_and_suggested_again(books: dict[str, Any]) -> None:
    c, base = books["client"], books["base"]
    supplier = party(books, "S01", "SUPPLIER")
    other = party(books, "S02", "SUPPLIER")
    main = bank(books)
    save(books, [
        line(document_no="J-1", description="Beans", external_document_no="MGC-26-0101",
             account_kind="ACCOUNT", account_ref=acc(books, "6100"),
             balancing_kind="SUPPLIER", balancing_ref=supplier, value="119.00"),
        line(document_no="J-2", description="Cups", external_document_no="PK-77",
             account_kind="ACCOUNT", account_ref=acc(books, "6100"),
             balancing_kind="SUPPLIER", balancing_ref=other, value="50.00"),
        line(document_no="J-3", description="Fee", account_kind="ACCOUNT",
             account_ref=acc(books, "6200"), balancing_kind="BANK", balancing_ref=main,
             value="20.00"),
    ])  # fmt: skip
    for sent in send(books)["entries"]:
        path = f"{base}/journal-entries/{sent['id']}"
        one = c.put_json(f"/api/w/{books['ws']['slug']}/one-person", {"enabled": True})
        assert one.status_code == 200, one.content
        assert c.post_json(f"{path}/approve", {}).status_code == 200
        assert c.post_json(f"{path}/post", {}).status_code == 200

    gl = c.get(f"{base}/reports/full-ledger?date_from=2026-01-01&date_to=2026-12-31").json()
    rent = next(a for a in gl["accounts"] if a["code"] == "6100")
    assert sorted(ln["external_document_no"] for ln in rent["lines"]) == ["MGC-26-0101", "PK-77"]
    fee = next(a for a in gl["accounts"] if a["code"] == "6200")
    assert fee["lines"][0]["external_document_no"] == ""
    csv = c.get(f"{base}/reports/full-ledger/export?date_from=2026-01-01&date_to=2026-12-31"
                "&format=csv").content.decode()  # fmt: skip
    assert "External doc. no." in csv.splitlines()[0]
    assert "MGC-26-0101" in csv

    def suggested(query: str) -> list[str]:
        got = c.get(f"{base}/entry-suggestions?field=external_document_no&{query}")
        assert got.status_code == 200, got.content
        return [s["value"] for s in got.json()]

    assert suggested("q=MGC") == ["MGC-26-0101"]
    assert suggested(f"q=&counterparty_id={other}") == ["PK-77"]
    assert "Beans" in [s["value"] for s in
                       c.get(f"{base}/entry-suggestions?field=memo&q=bea").json()]  # fmt: skip
