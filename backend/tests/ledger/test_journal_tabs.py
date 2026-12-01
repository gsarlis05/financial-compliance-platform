"""Journal tabs (#275): lines are kept per journal (Purchases, Sales, Bank, General and journals
added by hand), sent per journal, and their entries are numbered in that journal."""

from typing import Any

import pytest

pytestmark = pytest.mark.django_db
S19 = "CY:S19:open"


def acc(books: dict[str, Any], code: str) -> str:
    return str(books["accounts"][code]["id"])


def rent(books: dict[str, Any], doc: str, value: str = "119.00") -> dict[str, Any]:
    return {"accounting_date": "2026-03-10", "document_no": doc, "description": "Rent",
            "account_kind": "ACCOUNT", "account_ref": acc(books, "6100"),
            "balancing_kind": "ACCOUNT", "balancing_ref": acc(books, "1300"),
            "vat_code_id": S19, "typed": "AMOUNT", "value": value}  # fmt: skip


def tabs(books: dict[str, Any]) -> list[tuple[str, str, bool, int]]:
    got = books["client"].get(f"{books['base']}/journals")
    assert got.status_code == 200, got.content
    return [(t["code"], t["name"], t["standard"], t["lines"]) for t in got.json()]


def put(books: dict[str, Any], journal: str, lines: list[dict[str, Any]], expect: int = 200) -> Any:
    got = books["client"].put_json(f"{books['base']}/journal?journal={journal}", {"lines": lines})
    assert got.status_code == expect, got.content
    return got.json()


def test_the_standard_tabs_keep_their_own_lines(books: dict[str, Any]) -> None:
    assert tabs(books) == [("PJ", "Purchases", True, 0), ("SJ", "Sales", True, 0),
                           ("BJ", "Bank", True, 0), ("GJ", "General journal", True, 0)]  # fmt: skip
    put(books, "PJ", [rent(books, "P-1"), rent(books, "P-2")])
    put(books, "BJ", [rent(books, "B-1")])
    assert [t[3] for t in tabs(books)] == [2, 0, 1, 0]
    c, base = books["client"], books["base"]
    purchases = c.get(f"{base}/journal?journal=PJ").json()
    assert [ln["document_no"] for ln in purchases["lines"]] == ["P-1", "P-2"]
    assert purchases["total_amount"] == "238.00"
    assert c.get(f"{base}/journal").json()["lines"] == []  # the General journal tab
    missing = c.get(f"{base}/journal?journal=ZZ")
    assert missing.status_code == 404, missing.content


def test_sending_one_tab_numbers_its_entries_in_that_journal(books: dict[str, Any]) -> None:
    c, base = books["client"], books["base"]
    put(books, "PJ", [rent(books, "P-1"), rent(books, "P-2")])
    put(books, "BJ", [rent(books, "B-1")])
    sent = c.post_json(f"{base}/journal/send?journal=PJ", {})
    assert sent.status_code == 200, sent.content
    ids = [e["id"] for e in sent.json()["entries"]]
    assert len(ids) == 2
    for entry_id in ids:
        entry = c.get(f"{base}/journal-entries/{entry_id}").json()
        assert entry["journal"] == "PJ"
        assert entry["status"] == "SUBMITTED"
    assert [t[3] for t in tabs(books)] == [0, 0, 1, 0]  # the Bank lines wait
    found = c.get(f"{base}/journal-entries?journal=PJ").json()
    assert sorted(e["id"] for e in found) == sorted(ids)
    assert c.get(f"{base}/journal-entries?journal=BJ").json() == []


def test_journals_added_by_hand(books: dict[str, Any]) -> None:
    c, base = books["client"], books["base"]
    made = c.post_json(f"{base}/journals", {"code": "cash", "name": "Petty cash"})
    assert made.status_code == 201, made.content
    assert made.json() == {"code": "CASH", "name": "Petty cash", "standard": False, "lines": 0}
    assert tabs(books)[-1] == ("CASH", "Petty cash", False, 0)
    twice = c.post_json(f"{base}/journals", {"code": "CASH", "name": "Again"})
    assert twice.status_code == 409, twice.content
    bad = c.post_json(f"{base}/journals", {"code": "1X", "name": "Bad"})
    assert bad.status_code == 422, bad.content
    renamed = c.put_json(f"{base}/journals/CASH", {"name": "Cash box"})
    assert renamed.status_code == 200, renamed.content
    assert renamed.json()["name"] == "Cash box"

    put(books, "CASH", [rent(books, "C-1")])
    waiting = c.delete_json(f"{base}/journals/CASH")
    assert waiting.status_code == 409, waiting.content
    sent = c.post_json(f"{base}/journal/send?journal=CASH", {})
    assert sent.status_code == 200, sent.content
    entry = c.get(f"{base}/journal-entries/{sent.json()['entries'][0]['id']}").json()
    assert entry["journal"] == "CASH"
    kept = c.delete_json(f"{base}/journals/CASH")
    assert kept.status_code == 409, kept.content
    assert "rename it instead" in kept.json()["detail"]

    assert c.post_json(f"{base}/journals", {"code": "TEMP", "name": "Temp"}).status_code == 201
    gone = c.delete_json(f"{base}/journals/TEMP")
    assert gone.status_code == 204, gone.content
    assert "TEMP" not in [t[0] for t in tabs(books)]
    standard = c.delete_json(f"{base}/journals/PJ")
    assert standard.status_code == 409, standard.content
