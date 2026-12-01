# ADR-0074: Sales invoices that number and post themselves on approval
Status: **Accepted** (#267) · Date: 2026-12-01

## Context
The owner wants to issue invoices in the platform and download them as PDFs. An approved invoice
should be recorded in the books without retyping it, as a cash sale or a sale on credit. The
owner chose:
- the bank or cash account on each invoice (1300 by default);
- the income account on each line (4000 by default);
- the number given on approval, with no gaps;
- a PDF header with the company details and a logo.

## Decision
- **A module of its own**, `fcp.modules.invoicing`.
  - Its tables are invoice settings, invoices, invoice lines and number counters. All are
    tenant-owned, with FORCE RLS and composite tenant keys.
  - It reaches the ledger, parties and tenancy only through their `api.py`.
  - Permissions reuse the ledger's: create entries to prepare, approve entries to approve and
    credit, read entries to see, and manage ledger settings for the company details.
- **Lines:** a description, a quantity, a unit price, a VAT code and an income account.
  - Net = quantity × unit price, and VAT = net × the code's rate on the invoice date, with the
    entity's corrections (ADR-0072). Each is rounded half up to the cent.
  - The page works the figures out the same way while the person types.
  - Reverse charge, settlement and import codes are refused, since a sales invoice line cannot
    express them.
- **Lifecycle:** draft → sent for approval → issued → credited.
  - A draft can be changed or deleted. An invoice waiting for approval can be sent back with a
    reason.
  - Approval follows segregation of duties: someone else approves, unless the workspace is
    one-person (self-approval is recorded).
- **On approval, in one transaction:**
  - The next number of an unbroken yearly sequence is taken (`INV-2026-0001`). The counter row
    is locked, so numbers have no gaps and are never reused.
  - The customer, the company details and the lines are fixed in a snapshot. The PDF is always
    drawn from the snapshot.
  - The due date is the issue date plus the customer's payment terms on credit, and the issue
    date for cash.
  - The entry is posted through the ledger's `post_approved_document`: prepared by the person
    who prepared the invoice and approved by the approver, with every ledger rule applied.
    - **On credit:** the receivables control account is debited for the customer, with the
      invoice number and the due date, so the invoice is an open item.
    - **Cash:** the chosen bank or cash account is debited.
    - Revenue is credited per line, on its account with its VAT code, and output VAT per code,
      so the VAT return picks the invoice up.
- **Issued invoices never change.** Database triggers refuse updates to an issued invoice's
  figures and lines, and deletes.
- **Credit note:** the whole invoice is credited with a reason and a date no earlier than the
  invoice.
  - It is numbered from its own sequence (`CN-2026-0001`).
  - The entry is reversed through `reverse_approved_document`, never edited.
- **PDF:** reportlab with the platform's fonts, in English or Greek.
  - The logo is a PNG or JPEG of at most 500 KB, checked by its content.
  - The page shows the company details, the bill-to block, the lines, VAT by rate, the totals,
    the payment terms with the bank details, notes and a footer.
- Every change is audited: drafts, sending, sending back, approval, credit notes and the company
  details.

## Consequences
- An invoice is a ledger entry the moment it is approved: receivables, ageing, the VAT return
  and the statements see it with no extra step.
- A correction is a credit note followed by a new invoice; partial credit notes are not in this
  version.
- Invoices are in the entity's currency only, and supplier bills stay in the ledger's existing
  flow.
