# ADR-0092: Invoicing & Payroll is a separate app built from the platform's engines
Status: **Proposed** (owner request, 2026-12-24) · Date: 2026-12-24

## Context
The owner asked for an app separate from the platform that does invoicing and payroll, made from
the platform's code and data, and usable on laptops and on phones. #312 had parked the idea and
advised against a second codebase: the payroll rates, VAT codes and posting rules would then have
to be corrected in two places.

## Decision
- **One app, "Invoicing & Payroll"** (`invoicepay`), separate in everything a user meets: address,
  database, sign-ins, cookies, screens, installation and backups. No data passes between it and
  the platform.
- **The same engines, in the same repository.** `fcp.invoicepay` is a second Django project that
  installs only the 14 apps it needs. It uses the modules through their public `api.py`. The
  import contracts forbid the platform from depending on it.
- **Its own code is small:** setting up a company in one step (books, years, bank account, invoice
  details, one-person mode), recording a customer's payment against an invoice, and finishing a
  prepared entry with one button. All three go through the ledger: double entry, immutable posted
  entries and approval by a second person (ADR-0055) apply unchanged.
- **Laptops and phones: one responsive web app** that can be added to a phone's home screen. There
  is no app-store app and no offline mode: salaries and customers' data are not cached on the
  phone.
- **Shared screens:** invoices, customers, payroll, years and data export are the platform's
  components. Home, payments, reports, settings and the menu are the app's own.
- **Installed locally**, it listens on 127.0.0.1 only. There are no production settings: hosting
  needs the owner's approval.

## Consequences
- A corrected rate or a fixed bug reaches both apps from one change.
- A change to a shared screen must work in both. The app's tests run in CI beside the platform's.
- The payroll rates carry the same "pending verification" notice as on the platform.
- A company's books on the platform are not copied over: the app starts with a new company.
- Using it on a phone needs an address the phone can reach over HTTPS, so hosting, or a private
  secure link to the laptop, is a separate decision.
