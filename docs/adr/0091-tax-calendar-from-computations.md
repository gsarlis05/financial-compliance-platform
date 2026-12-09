# ADR-0091: Tax calendar fed from computations
Status: **Accepted** (#319; brief 28, M9-6; owner decision D4) · Date: 2026-12-09

## Context
The tax payment calendar of M3-5 holds only payments entered by hand: no due date was built in
until one could be sourced (decision #93). Brief 28 (D4) asks for items fed from the computations:
- the VAT return and its payment for each VAT period;
- corporate tax instalments and the final payment;
- payroll social insurance and PAYE for each pay run.

Each due-date rule must be sourced, versioned data. A rule without a readable source is not
entered, and the calendar says the date is not known (AC-R7).

## Decision
- **Due-date rules are data** (`taxrules/data/cy_due_dates.json`, `taxrules/due_dates.py`).
  - A rule states an obligation, the periods it covers (`effective_from`, `effective_to`), the
    number of months after the period's last month, and the day (or the last day).
  - A rule is refused unless every source has its URL and a locator. Overlapping rules for one
    obligation are refused.
  - An obligation without a rule must carry the reason. Its rules appear in the rule registry
    under `DUE_DATES`, with their hash and review status.
  - Corporate tax dates stay in the corporate tax rule sets, with those sets' sources.
- **No VAT or payroll rule is entered yet.** On 2026-12-08 no source for these dates could be
  read from the development environment:
  - `www.gov.cy` answers 403;
  - `mof.gov.cy` redirects there;
  - the professional summaries tried (PwC, KPMG, Andersen, Rödl & Partner, IBCCS, Avalara) do not
    resolve.

  Search-result snippets were not counted as reading a source. These items say "Not known" with
  the reason. A VAT item uses the due date the owner entered on the return, labelled as entered.
- **Derived on read, not stored.** As for the M9-5 flags, the items are worked out from the
  computations each time the calendar is read. The same computations give the same items, keyed
  by obligation and computation, so generating them is idempotent by construction. Nothing is
  written, and an amended return replaces its period's items instead of adding to them.
- **The owning modules register sources** (`register_due_source` in `registers`); `registers`
  imports none of them:
  - **VAT** (`tax`): one return item per VAT period, and a payment item per finalised or filed
    return, for the Box 5 amount payable.
    - The return is done when it is marked filed.
    - The payment is paid when a posted entry matches it. A matching entry is dated after the
      period, debits output VAT with the settlement code by exactly the payable amount, is not the
      prepared settlement entry, and is not reversed. Each entry pays one period.
  - **Payroll** (`payroll`): for each posted, live pay run, its contributions (not the provident
    fund) and its PAYE. Each is paid when the run's payment of that kind is posted.
  - **Corporate tax** (`projections`): the instalments and the final payment of the last and the
    current tax year, on the dates of their rule set.
    - The amount is the forecast tax paid that month by the latest published projection covering
      it; there is none without a projection.
    - An item is paid when a corporate tax payment entered by hand, with the same due date, is
      marked paid. Nothing in the ledger identifies a corporate tax payment.
- **Permissions.** Each source returns nothing for a user without its permission:
  - `tax.vat.read` for VAT;
  - `payroll.read` for payroll;
  - `planning.read` for corporate tax.

  The route needs `registers.commitment.read`. VAT payments are matched only for users who may
  read the ledger (`reports.read`).
- **Reminders reuse the M8 alerts** (`TAX_DUE`).
  - An item with a known date raises a warning when it falls due within 7 days, and a critical
    alert once overdue, until it is filed, paid or has nothing to pay.
  - Titles name the obligation, the period and the date, never an amount; the alert emails carry
    titles only.
  - Each alert's audience is its source's permission.
  - The check runs when the calendar screen is opened, or through
    `POST …/alerts/check-tax-due`. It is not part of the dashboard refresh, so it adds no alerts
    there.
- **Manual items stay.** The M3-5 tax payments are listed beside the computed items, unchanged.
  The cash forecast still reads only the manual items, so nothing is counted twice.

## Consequences
- Until a readable source is added, VAT and payroll due dates show as not known, or as the date
  the owner entered. No reminder is raised for an unknown date.
- Adding a rule is a reviewed change to the data file with its source and locator. Items then
  show the rule and its hash, and the registry lists it.
- Corporate tax payments are not matched from the ledger. The owner marks them paid by hand.
- Reminders need someone to open the calendar or call the check; there is no scheduled check yet.
