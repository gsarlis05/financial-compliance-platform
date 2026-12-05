# ADR-0079: Ledgers for a period or one posting, viewed, printed and exported
Status: **Accepted** (#292) · Date: 2026-12-05

## Context
The owner wants to view and print, from any date to any date, the ledgers their accounting system
offers next to the general ledger registers: the general ledger, customer and vendor ledgers, the
bank account ledger (the movements recorded on a bank account, by hand or from an imported
statement), VAT entries and the fixed asset ledger. Each should also open for one posting of
Posted journals. No maintenance ledger and no journal batches are wanted. Payroll, with its
employee ledger, is a separate issue.

## Decision
- **One book layout** (`fcp.core.export.book`): a title, the entity, the period, columns (text,
  date, amount, balance) and sections of blocks (one per customer, vendor, bank account, VAT code
  or asset), each with an optional opening balance, its lines, totals and an optional closing
  balance. One renderer gives CSV, XLSX and an A4 landscape PDF with a heading on every page, a
  "generated on" stamp and page numbers, in English or Greek. Amounts stay `Decimal`.
- **Ledgers built from posted lines only** (`ledger.subledgers`):
  - customer and vendor: lines on the receivable / payable control accounts, grouped by the
    counterparty, with document no., external document no., due date and running balance;
  - bank account: lines on each bank account's ledger account (money in, money out, balance),
    and a second section, "In the bank statement, not yet in the books", for imported statement
    lines not matched to an entry; they are in no balance;
  - VAT entries: one line per VAT code per entry, with tax point, counterparty, type (sale,
    purchase, reverse charge), VAT base and VAT amount;
  - fixed asset: acquisition, posted depreciation runs and disposal, with the book value.
- **Scope:** From/To dates (opening balance = everything posted before From), optionally one
  subject; or `posting=<key>` of Posted journals, which keeps only that posting's entries (no
  opening or closing balance) and also narrows the general ledger
  (`/reports/full-ledger?posting=`).
- **API:** `GET /ledgers/{kind}` (the book as JSON, cells as text) and
  `GET /ledgers/{kind}/export?format=pdf|xlsx|csv` (audited, `reports.read`). Unknown kinds are
  404; a missing period, From after To or an unknown subject is 422. At most 100,000 lines.
- **Screen:** a Ledgers page (Reports menu, "Tell me") with a tab per ledger, the period picker, a
  "Show" list for one subject, and Print (PDF), Excel and CSV links with the same scope. An opened
  row of Posted journals has a button per ledger for that posting.

## Consequences
- The page and the printed copy come from the same book, so they show the same figures.
- New ledgers (for example the employee ledger with payroll) add a builder, not a renderer.
- The general ledger keeps its own view and export (#269); it gains the posting filter only.
