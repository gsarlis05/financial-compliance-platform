# Invoices

**Customers and suppliers → Invoices.** Prepare a sales invoice, send it for approval, and
download its PDF. When it is approved, it gets its number and is recorded in the books by
itself.

## Before the first invoice
Open the **Company details on invoices** tab and fill in:
- the address, VAT number, phone and email;
- the bank, IBAN and BIC, shown under the payment terms;
- a footer line;
- a logo, as a PNG or JPEG of at most 500 KB.

The company name comes from the entity.

## Preparing an invoice
1. Choose **New invoice**.
2. Choose the **customer** by typing its code or name, and type the address to show on the
   invoice.
3. Choose **On credit** or **Cash**:
   - **on credit**, the due date is the invoice date plus the customer's payment terms;
   - **cash**, choose the bank or cash account that received the money (1300 by default).
4. Add the lines: a description, a quantity, a unit price, a VAT code and an income account
   (4000 by default). The net, the VAT and the totals are shown as you type.
5. **Save draft** keeps a draft that you can change or delete. **Send for approval** passes it
   on. In a one-person workspace, **Approve and issue** saves, sends and approves at once.

Reverse charge, import and settlement VAT codes cannot be used on a sales invoice.

## Approval
The approver can send an invoice back with a reason, or approve it. Approving:
- gives the next number, for example `INV-2026-0001`, with no gaps;
- fixes the invoice as it is: it can no longer be changed;
- posts the entry:

| | Debit | Credit |
|---|---|---|
| On credit | Receivables, for the customer, with the invoice number and due date | Each line's income account (net) and output VAT |
| Cash | The bank or cash account chosen | Each line's income account (net) and output VAT |

The invoice then shows **Download PDF** (in the language of the app) and a link to its entry.
An invoice on credit appears in the customer's open items and ageing, and every invoice appears
in the VAT return.

## Credit notes
An issued invoice cannot be edited. To cancel it, open it and **Issue a credit note** with a
reason and a date (not before the invoice). The credit note gets its own number, for example
`CN-2026-0001`, and the invoice's entry is reversed. To correct an invoice, credit it and issue
a new one.
