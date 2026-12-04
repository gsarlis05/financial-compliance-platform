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

## When to use New entry instead
Use **New entry** for:
- an entry split over several accounts;
- a reverse charge or import VAT, which need VAT on both sides or at customs.
