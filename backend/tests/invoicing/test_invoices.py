"""Sales invoices (#267): drafts with worked-out lines, approval that numbers the invoice and posts
its entry (cash or on credit), segregation of duties, credit notes, the PDF and the logo."""

import io
from typing import Any

import pytest
from django.db import IntegrityError, connection, transaction
from PIL import Image

from .conftest import join

pytestmark = pytest.mark.django_db
S19, R5, Z0, RC = "CY:S19:open", "CY:R5:open", "CY:Z0:open", "CY:RCEU19:open"
Make = Any


def customer(
    books: dict[str, Any], code: str = "C01", kind: str = "CUSTOMER", terms: int = 30
) -> str:
    body = {
        "code": code,
        "name": f"Customer {code} Ltd",
        "kind": kind,
        "payment_terms_days": terms,
        "vat_no": "CY99999999X",
    }
    made = books["client"].post_json(f"{books['base']}/counterparties", body)
    assert made.status_code == 201, made.content
    return str(made.json()["id"])


def one_person(books: dict[str, Any]) -> None:
    got = books["client"].put_json(f"/api/w/{books['ws']['slug']}/one-person", {"enabled": True})
    assert got.status_code == 200, got.content


def acc(books: dict[str, Any], code: str) -> str:
    return str(books["accounts"][code]["id"])


def body(books: dict[str, Any], party: str, **kw: Any) -> dict[str, Any]:
    return {
        "issue_date": "2026-03-10",
        "customer_id": party,
        "payment": "CREDIT",
        "customer_address": "1 Harbour Street\nLimassol",
        "lines": [
            {
                "description": "Roasted coffee 1 kg",
                "quantity": "12",
                "unit_price": "18.50",
                "vat_code_id": S19,
                "revenue_account_id": acc(books, "4000"),
            },
            {
                "description": "Machine service",
                "quantity": "1",
                "unit_price": "95.00",
                "vat_code_id": S19,
                "revenue_account_id": acc(books, "4100"),
            },
            {
                "description": "Cups (5%)",
                "quantity": "3",
                "unit_price": "3.33",
                "vat_code_id": R5,
                "revenue_account_id": acc(books, "4000"),
            },
        ],
        **kw,
    }


def create(
    books: dict[str, Any], data: dict[str, Any], client: Any = None, expect: int = 201
) -> Any:
    got = (client or books["client"]).post_json(f"{books['base']}/invoices", data)
    assert got.status_code == expect, got.content
    return got.json()


def act(
    books: dict[str, Any],
    inv: str,
    action: str,
    payload: Any = None,
    client: Any = None,
    expect: int = 200,
) -> Any:
    got = (client or books["client"]).post_json(
        f"{books['base']}/invoices/{inv}/{action}", payload or {}
    )
    assert got.status_code == expect, got.content
    return got.json()


def entry_lines(books: dict[str, Any], entry_id: str) -> tuple[Any, list[tuple[Any, ...]]]:
    got = books["client"].get(f"{books['base']}/journal-entries/{entry_id}").json()
    codes = {a["id"]: code for code, a in books["accounts"].items()}
    return got, sorted(
        (
            codes[ln["account_id"]],
            ln["debit"],
            ln["credit"],
            ln["vat_code_id"],
            bool(ln["counterparty_id"]),
            ln["reference"],
        )
        for ln in got["lines"]
    )


def test_a_credit_invoice_is_numbered_on_approval_and_posts_its_entry(
    books: dict[str, Any],
) -> None:
    party = customer(books)
    one_person(books)
    draft = create(books, body(books, party))
    assert draft["status"] == "DRAFT"
    assert draft["number"] == ""
    assert [(ln["net"], ln["vat"]) for ln in draft["lines"]] == [
        ("222.00", "42.18"),
        ("95.00", "18.05"),
        ("9.99", "0.50"),
    ]
    assert (draft["net"], draft["vat"], draft["gross"]) == ("326.99", "60.73", "387.72")
    assert draft["entry_id"] is None

    issued = act(books, draft["id"], "approve")
    assert issued["status"] == "ISSUED"
    assert issued["number"] == "INV-2026-0001"
    assert issued["due_date"] == "2026-04-09"
    assert issued["self_approved"] is True
    entry, lines = entry_lines(books, issued["entry_id"])
    assert entry["status"] == "POSTED"
    assert entry["accounting_date"] == "2026-03-10"
    assert lines == sorted(
        [
            ("1200", "387.72", "0.00", None, True, "INV-2026-0001"),
            ("4000", "0.00", "222.00", S19, False, "INV-2026-0001"),
            ("4100", "0.00", "95.00", S19, False, "INV-2026-0001"),
            ("4000", "0.00", "9.99", R5, False, "INV-2026-0001"),
            ("2120", "0.00", "60.23", S19, False, "INV-2026-0001"),
            ("2120", "0.00", "0.50", R5, False, "INV-2026-0001"),
        ]
    )
    second = act(books, create(books, body(books, party))["id"], "approve")
    assert second["number"] == "INV-2026-0002"
    items = (
        books["client"]
        .get(f"{books['base']}/open-items?as_of=2026-12-31&counterparty_id={party}")
        .json()
    )
    assert {i["reference"] for i in items} >= {"INV-2026-0001", "INV-2026-0002"}

    changed = books["client"].put_json(
        f"{books['base']}/invoices/{issued['id']}", body(books, party)
    )
    assert changed.status_code == 409
    assert (
        books["client"].delete_json(f"{books['base']}/invoices/{issued['id']}").status_code == 409
    )
    with (
        pytest.raises(IntegrityError, match="never changes"),
        transaction.atomic(),
        connection.cursor() as cursor,
    ):
        cursor.execute("UPDATE invoicing_invoice SET gross = 1 WHERE id = %s", [issued["id"]])


def test_a_cash_invoice_debits_the_account_chosen(books: dict[str, Any]) -> None:
    party = customer(books)
    one_person(books)
    refused = create(books, body(books, party, payment="CASH"), expect=422)
    assert "cash_account_id" in refused["errors"]
    made = create(books, body(books, party, payment="CASH", cash_account_id=acc(books, "1350")))
    issued = act(books, made["id"], "approve")
    assert issued["due_date"] == "2026-03-10"
    _, lines = entry_lines(books, issued["entry_id"])
    assert ("1350", "387.72", "0.00", None, False, "INV-2026-0001") in lines


def test_drafts_are_checked_line_by_line(books: dict[str, Any]) -> None:
    party = customer(books)
    supplier = customer(books, "S01", kind="SUPPLIER")
    data = body(books, party)
    data["lines"][0]["revenue_account_id"] = acc(books, "6100")
    data["lines"][1]["vat_code_id"] = RC
    data["lines"][2]["quantity"] = "0"
    errors = create(books, data, expect=422)["errors"]
    assert set(errors) == {"lines.0.revenue_account_id", "lines.1.vat_code_id", "lines.2.quantity"}
    assert "cannot be used on a sales invoice" in errors["lines.1.vat_code_id"][0]
    assert "customer_id" in create(books, body(books, supplier), expect=422)["errors"]
    assert "lines" in create(books, body(books, party, lines=[]), expect=422)["errors"]
    zero = body(books, party)
    zero["lines"] = [{**zero["lines"][0], "vat_code_id": Z0}]
    assert create(books, zero)["vat"] == "0.00"


def test_segregation_of_duties(books: dict[str, Any], make_user: Make, api_client: Make) -> None:
    party = customer(books)
    accountant = join(
        books["client"],
        books["ws"]["slug"],
        make_user("acc@example.test"),
        api_client,
        "accountant",
    )
    draft = create(books, body(books, party), client=accountant)
    act(books, draft["id"], "approve", expect=409)  # a draft must be sent first
    act(books, draft["id"], "submit", client=accountant)
    act(books, draft["id"], "approve", client=accountant, expect=403)
    back = act(books, draft["id"], "reject", {"reason": "Wrong price"})
    assert back["status"] == "DRAFT"
    assert back["rejection_reason"] == "Wrong price"
    act(books, draft["id"], "submit", client=accountant)
    issued = act(books, draft["id"], "approve")
    assert issued["self_approved"] is False
    entry, _ = entry_lines(books, issued["entry_id"])
    assert entry["status"] == "POSTED"
    own = create(books, body(books, party))
    act(books, own["id"], "submit")
    refused = act(books, own["id"], "approve", expect=409)
    assert "someone else" in refused["detail"]


def test_a_credit_note_reverses_the_whole_invoice(books: dict[str, Any]) -> None:
    party = customer(books)
    one_person(books)
    issued = act(books, create(books, body(books, party))["id"], "approve")
    assert act(books, issued["id"], "credit", {"reason": " "}, expect=422)
    too_early = act(
        books, issued["id"], "credit", {"reason": "Returned", "on": "2026-03-01"}, expect=422
    )
    assert "before its invoice" in too_early["detail"]
    credited = act(books, issued["id"], "credit", {"reason": "Goods returned", "on": "2026-03-20"})
    assert credited["status"] == "CREDITED"
    assert credited["credit_note_number"] == "CN-2026-0001"
    reversal, lines = entry_lines(books, credited["credit_entry_id"])
    assert reversal["accounting_date"] == "2026-03-20"
    assert ("1200", "0.00", "387.72", None, True, "INV-2026-0001") in lines
    original, _ = entry_lines(books, issued["entry_id"])
    assert original["reversed_by_entry_id"] == credited["credit_entry_id"]
    act(books, issued["id"], "credit", {"reason": "Again"}, expect=409)


def png() -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (120, 40), (40, 90, 60)).save(buffer, format="PNG")
    return buffer.getvalue()


def test_company_details_logo_and_pdf(books: dict[str, Any]) -> None:
    c, base = books["client"], books["base"]
    party = customer(books)
    one_person(books)
    saved = c.put_json(
        f"{base}/invoice-settings",
        {
            "address": "4 Roastery Lane, Limassol",
            "vat_no": "CY10000000A",
            "iban": "cy00 0000 0000 0000",
            "bank_name": "Example Bank",
            "footer": "Thank you",
        },
    )
    assert saved.status_code == 200, saved.content
    assert saved.json()["iban"] == "CY00000000000000"
    assert saved.json()["has_logo"] is False
    bad = c.post(
        f"{base}/invoice-settings/logo", {"file": io.BytesIO(b"GIF89a....")}, headers=c._csrf()
    )
    assert bad.status_code == 422
    good = c.post(f"{base}/invoice-settings/logo", {"file": io.BytesIO(png())}, headers=c._csrf())
    assert good.status_code == 200, good.content
    assert good.json()["has_logo"] is True
    assert c.get(f"{base}/invoice-settings/logo")["Content-Type"] == "image/png"

    draft = create(books, body(books, party))
    for lang in ("en", "el"):
        got = c.get(f"{base}/invoices/{draft['id']}/pdf?lang={lang}")
        assert got.status_code == 200
        assert got.content.startswith(b"%PDF")
        assert got["Content-Disposition"].startswith('attachment; filename="invoice-draft-')
    issued = act(books, draft["id"], "approve")
    got = c.get(f"{base}/invoices/{issued['id']}/pdf")
    assert got["Content-Disposition"] == 'attachment; filename="invoice-INV-2026-0001.pdf"'
    listed = c.get(f"{base}/invoices?status=ISSUED").json()
    assert [i["number"] for i in listed] == ["INV-2026-0001"]
    assert listed[0]["customer_name"] == "Customer C01 Ltd"


def test_an_invoice_is_a_sales_row_of_posted_journals(books: dict[str, Any]) -> None:
    """#291: an invoice's entry is a row of its own with source code SALES."""
    party = customer(books)
    one_person(books)
    made = create(books, body(books, party, payment="CASH", cash_account_id=acc(books, "1350")))
    issued = act(books, made["id"], "approve")
    rows = books["client"].get(f"{books['base']}/posted-journals").json()
    [row] = [r for r in rows if r["first_entry_id"] == issued["entry_id"]]
    assert (row["source_code"], row["entries"], row["posted"]) == ("SALES", 1, 1)
