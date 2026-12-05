"""Posted journals (#289): every batch sent from a journal tab as one row, other entries one row
each, and the edit of a posted entry: its reversal and the corrected entry, in the same journal and
row, approved, sent back and posted together. The posted entry itself never changes."""

from typing import Any

import pytest

from .test_journal import acc, line, save, send

pytestmark = pytest.mark.django_db


def one_person(books: dict[str, Any]) -> None:
    got = books["client"].put_json(f"/api/w/{books['ws']['slug']}/one-person", {"enabled": True})
    assert got.status_code == 200, got.content


def act(books: dict[str, Any], entry_id: str, action: str, expect: int = 200, **body: Any) -> Any:
    got = books["client"].post_json(f"{books['base']}/journal-entries/{entry_id}/{action}", body)
    assert got.status_code == expect, got.content
    return got.json()


def entry(books: dict[str, Any], entry_id: str) -> Any:
    return books["client"].get(f"{books['base']}/journal-entries/{entry_id}").json()


def rows(books: dict[str, Any]) -> list[Any]:
    got = books["client"].get(f"{books['base']}/posted-journals")
    assert got.status_code == 200, got.content
    return list(got.json())


def two_lines_posted(books: dict[str, Any]) -> list[str]:
    save(books, [
        line(document_no="J-1", description="Rent", account_kind="ACCOUNT",
             account_ref=acc(books, "6100"), balancing_kind="ACCOUNT",
             balancing_ref=acc(books, "1300"), value="500.00"),
        line(document_no="J-2", description="Fee", account_kind="ACCOUNT",
             account_ref=acc(books, "6200"), balancing_kind="ACCOUNT",
             balancing_ref=acc(books, "1300"), value="20.00"),
    ])  # fmt: skip
    ids = [str(e["id"]) for e in send(books)["entries"]]
    one_person(books)
    for entry_id in ids:
        act(books, entry_id, "approve")
        act(books, entry_id, "post")
    return ids


def corrected_body(books: dict[str, Any], amount: str) -> dict[str, Any]:
    return {
        "accounting_date": "2026-03-10",
        "description": "J-1 · Rent",
        "lines": [
            {"account_id": acc(books, "6100"), "debit": amount, "credit": "0.00"},
            {"account_id": acc(books, "1300"), "debit": "0.00", "credit": amount},
        ],
    }


def test_a_send_is_one_row_and_other_entries_a_row_each(books: dict[str, Any]) -> None:
    c, base = books["client"], books["base"]
    ids = two_lines_posted(books)
    alone = c.post_json(f"{base}/journal-entries", {
        "accounting_date": "2026-03-11", "description": "Split entry",
        "lines": [{"account_id": acc(books, "6200"), "debit": "5.00", "credit": "0.00"},
                  {"account_id": acc(books, "1300"), "debit": "0.00", "credit": "5.00"}],
    })  # fmt: skip
    assert alone.status_code == 201, alone.content
    act(books, alone.json()["id"], "submit")

    newest, first = rows(books)
    assert (first["no"], first["journal"], first["entries"], first["posted"]) == (1, "GJ", 2, 2)
    assert (first["first_entry"], first["last_entry"], first["total"]) == ("GJ-1", "GJ-2",
                                                                         "520.00")  # fmt: skip
    assert (newest["no"], newest["entries"], newest["waiting"]) == (2, 1, 1)
    assert first["user"]
    assert (first["source_code"], newest["source_code"]) == ("GENJNL", "SPLIT")
    assert first["first_entry_id"] == ids[0]
    assert first["last_entry_id"] == ids[1]

    detail = c.get(f"{base}/posted-journals/{first['key']}").json()
    assert [e["id"] for e in detail["items"]] == ids
    assert detail["items"][0]["approved_by_name"] == detail["items"][0]["prepared_by_name"]
    missing = f"{base}/posted-journals/b-00000000-0000-0000-0000-000000000000"
    assert c.get(missing).status_code == 404


def test_an_edit_reverses_and_corrects_in_the_same_row(books: dict[str, Any]) -> None:
    c, base = books["client"], books["base"]
    rent, _ = two_lines_posted(books)
    before = entry(books, rent)

    made = c.post_json(f"{base}/journal-entries/{rent}/edit", corrected_body(books, "450.00"))
    assert made.status_code == 201, made.content
    reversal, corrected = made.json()["reversal"], made.json()["corrected"]
    assert (reversal["status"], corrected["status"]) == ("SUBMITTED", "SUBMITTED")
    assert reversal["edit_of_id"] == corrected["edit_of_id"] == rent
    assert reversal["batch_id"] == corrected["batch_id"] == before["batch_id"]
    assert reversal["journal"] == corrected["journal"] == "GJ"
    # The posted entry is untouched while the edit waits, and cannot be edited twice at once.
    assert entry(books, rent)["lines"] == before["lines"]
    assert c.post_json(f"{base}/journal-entries/{rent}/edit",
                       corrected_body(books, "1.00")).status_code == 409  # fmt: skip

    act(books, corrected["id"], "approve")  # approving one approves both
    assert entry(books, reversal["id"])["status"] == "APPROVED"
    act(books, corrected["id"], "post")  # posting one posts both, the reversal first
    got_rev, got_cor = entry(books, reversal["id"]), entry(books, corrected["id"])
    assert (got_rev["status"], got_cor["status"]) == ("POSTED", "POSTED")
    assert (got_rev["entry_no"], got_cor["entry_no"]) == (3, 4)

    original = entry(books, rent)
    assert original["status"] == "POSTED"
    assert original["lines"] == before["lines"]
    assert original["reversed_by_entry_id"] == reversal["id"]
    [edit] = original["edits"]
    assert (edit["reversal_ref"], edit["corrected_ref"], edit["status"]) == ("GJ-3", "GJ-4",
                                                                           "POSTED")  # fmt: skip
    assert edit["approved_by_name"]
    assert edit["approved_at"]
    assert got_cor["edit_of_ref"] == "GJ-1"

    [row] = rows(books)
    assert (row["entries"], row["posted"], row["last_entry"]) == (4, 4, "GJ-4")
    gl = c.get(f"{base}/reports/full-ledger?date_from=2026-01-01&date_to=2026-12-31").json()
    rent_account = next(a for a in gl["accounts"] if a["code"] == "6100")
    assert (rent_account["total_debit"], rent_account["total_credit"]) == ("950.00", "500.00")

    # The corrected entry can itself be edited later, and stays in the same row.
    again = c.post_json(f"{base}/journal-entries/{corrected['id']}/edit",
                        corrected_body(books, "440.00"))  # fmt: skip
    assert again.status_code == 201, again.content
    assert len(rows(books)) == 1


def test_sending_an_edit_back_sends_back_both(books: dict[str, Any]) -> None:
    c, base = books["client"], books["base"]
    rent, _ = two_lines_posted(books)
    made = c.post_json(f"{base}/journal-entries/{rent}/edit", corrected_body(books, "450.00"))
    reversal, corrected = made.json()["reversal"], made.json()["corrected"]
    act(books, reversal["id"], "reject", reason="Wrong amount")
    assert entry(books, corrected["id"])["status"] == "REJECTED"
    act(books, corrected["id"], "submit", expect=409)
    assert entry(books, rent)["edits"] == []
    # The entry can be edited again.
    again = c.post_json(f"{base}/journal-entries/{rent}/edit", corrected_body(books, "460.00"))
    assert again.status_code == 201, again.content
    [row] = rows(books)
    assert (row["sent_back"], row["waiting"]) == (2, 2)
