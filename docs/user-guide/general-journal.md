# General journal

**Bookkeeping → General journal.** Each line is a whole entry, so you can enter many entries
quickly and send them for approval together.

The whole line fits the screen, with no sideways scrolling:

| Posting date | Document no. | External document no. | Account type | Account no. | Description | VAT code | Amount | VAT base amount | VAT amount | Bal. account type | Bal. account no. |
|---|---|---|---|---|---|---|---|---|---|---|---|
| 08/12/2025 | J251208-01 | ADV-2025-118 | G/L account | 6200 · Professional fees | Tax advice | S19 | **119.00** | 100.00 | 19.00 | Bank | 1300 · Main account |

## How a line works
- **Debit and credit.** A positive amount debits the account and credits the balancing account.
  A negative amount does the opposite: the account is credited and the balancing account debited.
- **Amount or VAT base amount.** Type either one:
  - type the amount (including VAT), and the base and VAT are worked out;
  - type the VAT base amount (the net), and the VAT and amount are worked out.

  The figure you typed is shown in bold and kept exactly. The VAT is rounded to the cent, so the
  line always balances. Without a VAT code, the base equals the amount.
- **Account types.** For the account and for the balancing account, first choose the type:
  - **G/L account:** the chart of accounts (receivables, payables and VAT accounts are reached
    through Customer, Vendor and the VAT code instead);
  - **Vendor:** your suppliers, posted to payables;
  - **Customer:** your customers, posted to receivables;
  - **Bank:** only the bank accounts registered on the **Bank** screen, posted to that bank's
    ledger account (for example 1300).

  You choose the types on the first line yourself; every new line starts with the same types as
  the line above (never the same numbers). Change them on any line when you need to.
- **Account numbers by typing.** In Account no. and Bal. account no., type the number (`6200`)
  and press Tab, or part of a name (`rent`) and choose from the list with the arrow keys and
  Enter or with the mouse. The list holds only accounts of the type chosen.
- **External document no.** The other party's own number, for example the supplier's invoice
  number. It is kept on the entry and shown in the general ledger (and its PDF, XLSX and CSV), so
  you can find the entry from the supplier's invoice during an audit.
- **Suggestions.** In Description and External document no., up to five things you have written
  before in this company appear under the box as you type; pick one with the arrow keys and
  Enter or with the mouse, or keep typing. External numbers are suggested from the same vendor or
  customer, which also helps you notice an invoice entered twice.
- **Where the VAT goes.** The VAT is split from the income or expense account, or from the asset
  when you buy one. It goes to output VAT for sales and to input VAT for purchases.

## Tabs: one per journal
The journal has a tab for each journal: **Purchases**, **Sales**, **Bank** and **General**.
- Each tab keeps its own lines. A number on a tab shows how many lines are waiting there, and a
  dot shows a tab with changes not yet saved. Switching tabs never loses what you typed.
- Each journal numbers its own entries: the Purchases tab gives PJ-1, PJ-2, the Sales tab SJ-1,
  the Bank tab BJ-1.
- **+ New journal** adds a tab of your own, for example code **CASH** and name **Petty cash**.
  Its entries are numbered CASH-1, CASH-2. You can **Rename** any journal, and **Remove** one you
  added while it has no entries and no lines.
- To find entries later, open **Journal entries** and choose the journal. **See this journal's
  entries**, shown after sending, does the same.

The account boxes show the account's number; its name is shown under it in small text.

## Saving and sending
- **The next line appears by itself:** as soon as a line has a date, both accounts and an
  amount, an empty line follows with the same date and the next document number, so you can keep
  typing. **Add line** does the same by hand. Empty lines at the end are never saved or sent.
- **Save** keeps the lines of the tab you are in, even unfinished ones. Only you see them, and
  nothing is in the books yet. Keep adding to them until the work is done.
- **Send for approval** turns every line of that tab into an entry and sends them all for
  approval. The other tabs keep their lines.
  - If a line has a problem, nothing is sent, and the problem is shown under that line.
  - Then approve and post the entries in **Approvals**, as usual.

## Posted journals
The **Posted journals** tab, after the journal tabs, lists what was sent, the newest first:
- every **Send for approval** from a journal tab is one row, however many lines it had;
- any other entry (an invoice, a split entry, an import) is a row of its own;
- each row shows, like a general ledger register: its **No.**, **creation date** and **time**, the
  **user** who sent it, the **source code** (PURCHASES, SALES, BANK or GENJNL for a journal tab;
  SALES for an invoice or credit note; FIXEDASSET for depreciation; VATSETTLE and VATIMPORT for
  VAT; IMPORT for a bank statement line; SPLIT for a split entry; SYSTEM for other entries the
  platform prepares), the journal, the **from** and **to entry no.** (open them
  with a click), how many entries, the total, and the status, for example **48 posted, 2
  waiting**.

Open a row to see its entries. Each shows the accounts debited and credited, the description and
external document no., who prepared it, who approved it, and whether it was edited.

## Editing a posted entry
A posted entry is never changed: the VAT return, the general ledger and the audit trail rely on
it. To correct one, choose **Edit** (in Posted journals or on the entry's page):
1. Change what is wrong and choose **Send for approval**. No reason is needed.
2. Two entries go for approval in the same journal and row: the **reversal**, which cancels the
   entry, and the **corrected entry**. They are dated on the entry's date while its period is
   open, otherwise on the first open day after it.
3. Approving, sending back or posting one of them does the same to the other. In a one-person
   workspace you approve it yourself.

The entry then shows **Edited on …** with links to both, the lines before and after the edit, who
approved the entry and who approved the edit. If the edit is sent back, edit the entry again.
Entries made from an invoice or another document are corrected there (for example with a credit
note).

## When to use Split entry instead
**New entry** opens the general journal. Use **Split entry** (on Journal entries) for:
- an entry split over several accounts;
- a reverse charge or import VAT, which need VAT on both sides or at customs.
