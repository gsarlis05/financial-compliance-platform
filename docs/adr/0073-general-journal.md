# ADR-0073: The general journal: one line is one entry
Status: **Accepted** (#263) · Date: 2026-12-01

## Context
The owner enters most entries the way their current accounting system's general journal works:
one line per entry, with an account, a balancing account and one amount. The New entry screen
asks for a debit and a credit per account line, which is slow for that kind of work. The owner
asked for:
- one line to be a whole entry;
- the net amount, the VAT and the total visible while typing;
- the amount or the net to be typed, either one;
- many lines entered first, then sent for approval together;
- accounts chosen by typing, like VAT codes.

## Decision
- **Draft lines are their own table**, `ledger_journal_draft_line`.
  - It is tenant-owned, with FORCE RLS and a composite tenant key.
  - Lines belong to one person and one legal entity.
  - They are not part of the books: no balance, report or VAT return reads them.
  - Saving replaces the person's lines, and nothing is checked except the shape, so an
    unfinished line can be kept.
- **The columns:** date, document no., account, description, VAT code, amount, net, VAT and
  balancing account.
  - The account and the balancing account are each a ledger account, a customer or a supplier.
    A customer posts to the receivables control account, a supplier to the payables control
    account, with the counterparty set.
  - Control accounts and VAT accounts cannot be chosen directly: choose the customer, the
    supplier or a VAT code instead.
- **Sign:** a positive amount debits the account and credits the balancing account; a negative
  amount does the opposite.
- **VAT:** worked out from the code's rate on the line's date, including the entity's corrections
  (ADR-0072).
  - If the amount is typed, net = amount / (1 + rate) and VAT = amount − net.
  - If the net is typed, VAT = net × rate and amount = net + VAT.
  - Rounding is half up to the cent, and the typed figure is kept exactly.
  - The split goes on the income or expense side if there is one. Otherwise it goes on the side
    that is not a customer or supplier.
  - The VAT goes to the output VAT account for income and to the input VAT account otherwise, on
    the same side as the net.
  - The VAT code is recorded on the net line and on the VAT line, as the VAT return expects.
  - Codes that one line cannot express are refused with a pointer to New entry: reverse charge,
    import VAT and settlement.
- **Sending** turns each line into a normal entry through `entries.create_draft` and submits it,
  all in one transaction.
  - Every problem is reported against its line (`lines.<n>`), and nothing is sent until all lines
    pass.
  - The draft lines are then removed, and the send is audited.
  - The entries follow every ledger rule: they balance, the period checks apply, approval (or
    self-approval in a one-person workspace) applies, and they are audited.
- **Account picker:** the same combobox as the VAT code picker. Type a code from its start or a
  name anywhere, then choose with the arrow keys and Enter. It replaces the account list on the
  New entry screen too.

## Consequences
- The ledger, its rules and the VAT return are unchanged; the journal only builds entries.
- A line's figures shown while typing (Decimal, half up) are the ones the server works out again
  when it keeps the lines.
- One line cannot hold a split over several accounts, a reverse charge or import VAT; New entry
  stays for those.
