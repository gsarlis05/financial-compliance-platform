# ADR-0077: The journal line laid out like the owner's accounting system
Status: **Accepted** (#287) · Date: 2026-12-04

## Context
The owner keeps books in a desktop accounting system and wants the general journal line to read
the same way, left to right, on one row that fits the screen: posting date, document no.,
external document no., account type, account no., description, VAT code, amount, VAT base amount,
VAT amount, bal. account type, bal. account no.

## Decision
- **Account types** are G/L account, Vendor, Customer and **Bank** (new). A Bank side names a
  bank account of the Bank screen (`banking.BankAccount`, read through the app registry so the
  ledger does not import the banking module) and posts to its ledger account. Control and VAT
  accounts stay out of the G/L list.
- **The types carry forward:** a new line copies the types of the line above, never the numbers;
  the first line's types are chosen by hand.
- **External document no.** (35 characters, as in common accounting systems) is a field of the
  journal line (`ledger_journal_line.external_document_no`) and of the draft line. It is part of
  the entry's content hash only when it is filled, so every existing entry hashes as before. A
  reversal copies it. The general ledger shows it, exports it and searches it.
- **Suggestions** reuse the existing typing suggestions (`/entry-suggestions`): the description
  from earlier line memos, the external no. from earlier lines, narrowed to the line's customer or
  vendor; five at most.
- **Fit:** the journal table has fixed column widths and full page width; long names end in "…"
  and show in full in their list.

## Consequences
- Posted entries keep what they have; the new number fills in from new entries on.
- A Bank side cannot hold a bank account that has been made inactive.
