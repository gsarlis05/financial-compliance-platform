# ADR-0075: Journal tabs are ledger journals
Status: **Accepted** (#275) · Date: 2026-12-01

## Context
The owner wants the general journal split into tabs: **Purchases**, **Sales** and **Bank**, plus
tabs added by hand. Lines in each tab are kept until the work is done, then sent for approval.
Entries should also be quicker to find afterwards.

## Decision
- **A tab is a ledger journal** (`ledger_journal`, which already exists).
  - Every entity has four standard journals: Purchases (PJ), Sales (SJ), Bank (BJ) and General
    (GJ). They are created on first use and cannot be removed.
  - More journals are added by hand: a code of 2 to 10 capital letters or digits starting with a
    letter, and a name. This needs the ledger settings permission, and is audited.
  - A journal can be renamed. A journal added by hand can be removed only while it has no entries
    and no draft lines.
- **Each journal numbers its own entries**, per fiscal year, as before (`ledger_entry_sequence`).
  An entry sent from the Purchases tab is PJ-1, PJ-2, and so on.
- **Draft lines carry their journal** (`journal_code` on `ledger_journal_draft_line`, GJ by
  default, so existing lines stay in the General tab).
  - Saving, reading and sending work on one journal at a time.
  - Sending a tab creates its entries in that journal. The other tabs are untouched.
- **Finding entries:** the journal entries list can be filtered by journal (`?journal=PJ`).
- **Screen:** one tab per journal, standard ones first, with a count of the lines waiting. A tab,
  once opened, stays open while the person switches, so nothing typed is lost; a dot marks a tab
  with unsaved changes.

## Consequences
- Every ledger rule is unchanged: a journal is only where an entry is numbered and filed.
- Invoices still post to the General journal (GJ). Moving them to Sales is a separate decision.
- Entry numbers already given in GJ stay as they are.
