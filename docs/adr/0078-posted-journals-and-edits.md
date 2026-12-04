# ADR-0078: Posted journals, and editing a posted entry by reversal and correction
Status: **Accepted** (#289) · Date: 2026-12-04

## Context
The owner wants a list of what was sent, like the general ledger registers of their accounting
system: when 50 lines are sent for approval together, they are one row; opening the row shows the
entries; an entry that is wrong can be edited, the edit goes for approval and stays in the same
journal and row, marked as edited, with who approved the entry and who approved the edit. The New
entry buttons should open the general journal.

Posted entries are immutable (CLAUDE.md, doc 05 §4): they feed VAT returns, locked periods,
integrity checks and the audit trail. So an edit cannot change the posted entry.

## Decision
- **Posting batch** (`ledger_posting_batch`, RLS): one per send from a journal tab, with its
  journal and who sent it. Entries get a nullable `batch`. Other entries (invoices, split entries,
  imports) have none and are rows of their own. Drafts and voided entries are not shown.
- **Edit of a posted entry** (`POST /journal-entries/{id}/edit`, `corrections.edit`): makes the
  exact **reversal** of the entry and the **corrected entry** (an ADJUSTMENT related to it), both
  with `edit_of` = the entry, in its journal and batch, and submits both. No reason is asked for
  (the stored reason is "Edited"). Dated on the entry's date while its period is open, otherwise
  on the first open day after it (`_reversal_date`).
- **Together:** approving, sending back or posting one of the two does the same to the other; the
  reversal is posted first. A sent-back edit cannot be sent again: the entry is edited again.
  Only one edit can wait at a time; the corrected entry can itself be edited later.
- Entries made from documents (`source = SYSTEM`: invoices, depreciation, exchange differences)
  and opening and closing entries are corrected where they come from, not edited here.
- `edit_of` is in the content hash only when set, so earlier entries hash as before.
- **Screens:** a Posted journals tab next to the journal tabs (No., date, time, user, journal,
  entries, from/to entry, total, status such as "48 posted, 2 waiting"); a row opens to its entries
  with the accounts debited and credited, preparer, approver, edit approver and "Edited on …"
  links. An entry's page shows the lines before and after the edit. New entry opens the general
  journal; the many-line form stays as **Split entry**.

## Consequences
- The posted entry stays exactly as posted; the books show the reversal and the correction, so
  the VAT return, the general ledger and the audit trail see both.
- Rows are numbered in the order they were made, computed when listed (not stored).
- Entries sent before this change have no batch, so each is a row of its own.
