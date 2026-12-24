# The Invoicing & Payroll app

A separate app for sending invoices and paying staff. It has its own address, sign-in and data,
and can run beside the platform on the same computer.

## Install (once)
You need **Docker** (Docker Desktop on macOS or Windows; on Windows run the commands in WSL).
1. Open a terminal in the project's folder.
2. Run `scripts/local/invoicepay.sh install --email you@example.com`. It prints a **first
   password**, once.
3. Open **http://localhost:8090** and sign in. You choose your own password and set up an
   authenticator app.
4. Type your company's legal name and choose **Create company**. The bank and IBAN are shown on
   your invoices; you can add them later.

## Invoices
1. **More → Customers → New**: add the customer.
2. **Invoices → New invoice**: choose the customer, add the lines, then **Approve and issue**.
   The invoice gets its number and its PDF. See [Invoices](invoices.md).
3. **Payments**: every unpaid invoice, with what is still owed. Choose **Record payment** when
   money comes in, in full or in part. On a phone, **Share** sends the PDF by mail or message.

## Payroll
1. **Payroll → Add employee**: name, start date and monthly salary. Add the IBAN to pay by bank
   file, and the e-mail to send payslips.
2. **Pay runs → New pay run**: choose the month, look at the figures, then **Prepare the draft
   entry**.
3. Under **Waiting for you**, choose **Approve and post**.
4. Open the pay run for the payslips, the payment of the net pay, the contributions and the tax,
   and the bank's SEPA file. Approve each payment in the same way. See [Payroll](payroll.md).

**The payroll rates are pending verification by a professional.** Check the figures before you
pay. The app submits nothing to any authority and makes no bank payment.

## Reports
**More → Reports** gives the general, customer, employee, VAT and bank ledgers for the dates you
choose, as PDF, Excel or CSV.

## On a phone
The screens fit a phone, with the menu at the bottom. Installed as above, the app answers only on
the computer it runs on. To open it on a phone, it must be hosted at a secure (HTTPS) address or
reached through a private secure link; neither is set up. Once it has such an address, open it on
the phone and choose **Add to Home Screen** (iPhone: Share; Android: browser menu).

## Everyday commands
| Command (`scripts/local/invoicepay.sh …`) | What it does |
|---|---|
| `start`, `stop`, `status` | Start, stop (data kept), show what runs |
| `backup` | Writes `backups/invoicepay-<date>.tar.gz`: your data, sign-ins and secrets. Keep it safe |
| `restore <file>` | Replaces everything with a backup, after you type `RESTORE` |
| `upgrade` | After `git pull`: backs up, rebuilds, updates the database, checks the books |
| `verify` | Checks the audit trail and the ledger. This also runs every night |

E-mails the app sends (payslips) appear at **http://localhost:8026**; none leaves the computer.
