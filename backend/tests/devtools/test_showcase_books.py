"""The showcase company's books (pure): balanced, inside the dates, one bank line per payment."""

from collections import Counter
from datetime import date
from decimal import Decimal

from fcp.devtools.showcase import books as b


def test_the_books_are_deterministic_balanced_and_inside_the_dates() -> None:
    first, second = b.build(7), b.build(7)
    assert [e.description for e in first.entries] == [e.description for e in second.entries]
    for entry in first.entries:
        assert entry.balanced(), entry.description
        assert b.FIRST_DAY <= entry.day <= b.CUTOFF, entry.description
        assert all(ln.debit >= 0 and ln.credit >= 0 for ln in entry.lines)
    assert [e.day for e in first.events] == sorted(e.day for e in first.events)


def test_every_invoice_number_is_used_once_and_receipts_refer_to_it() -> None:
    books = b.build()
    invoices = Counter(ln.reference for e in books.entries for ln in e.lines
                       if ln.account == "1200" and ln.debit)  # fmt: skip
    assert invoices
    assert max(invoices.values()) == 1
    receipts = {ln.reference for e in books.entries for ln in e.lines
                if ln.account == "1200" and ln.credit}  # fmt: skip
    assert receipts <= set(invoices)
    open_items = set(invoices) - receipts
    assert open_items, "some invoices are still open at the end of November"


def test_bank_lines_and_vat() -> None:
    books = b.build()
    for entry in books.entries[1:]:  # the opening entry is the statement's opening balance
        if entry.bank_amount:
            assert entry.bank_text, entry.description
            assert entry.bank_ref, entry.description
        for ln in entry.lines:
            if ln.account in ("2120", "1220"):
                assert ln.vat == "CY:S19:open"
            if ln.account in ("1200", "2100") and not entry.description.startswith("Opening"):
                assert ln.party
    # The bank never goes overdrawn (before VAT and tax payments, which the loader adds).
    balance, lowest = books.opening_bank, books.opening_bank
    for entry in books.entries[1:]:
        balance += entry.bank_amount
        lowest = min(lowest, balance)
    assert lowest > Decimal("20000")
    assert {d for d, *_ in books.unbooked} <= {date(2026, 11, d) for d in range(1, 31)}


def test_the_steps_between_entries() -> None:
    kinds = Counter(e.kind for e in b.build().events)
    assert kinds["DEPRECIATION"] == 23  # January 2025 to November 2026
    assert kinds["VAT_QUARTER"] == 7  # 2025 Q1 to 2026 Q3
    assert kinds["YEAR_END"] == kinds["TAX_PAYMENT"] == 1
