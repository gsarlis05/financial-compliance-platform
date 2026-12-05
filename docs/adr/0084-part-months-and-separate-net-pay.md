# ADR-0084: Part months and paying one employee's net pay
Status: **Accepted** (#304) · Date: 2026-12-05

## Context
The fifth payroll issue covers employees who join or leave during a month, and paying one
employee's net pay on its own (a leaver's final pay, for example). Until now, a pay run paid every
employee employed in the month their whole monthly salary unless the salary was typed in, and a
run's net pay was paid in one payment. The owner chose calendar days for part months
(2026-12-05).

## Decision
- **Calendar days** (`calc.days_employed`, `calc.month_salary`). The default salary for a month is
  the monthly salary x days employed ÷ the month's calendar days, rounded half up to the cent.
  The days run from the later of the start date and the 1st, to the earlier of the leaving date
  and the month's last day, both included. A whole month keeps the monthly salary unchanged.
  - This applies to the pay run preview, the single-employee month view, and earlier months
    assumed paid when there is no run for them.
  - A typed salary still overrides it.
  - The line stores the days (`payroll_pay_run_line.days`; null for a whole month). The line,
    the month view and the payslip say "10 of 30 days".
- **The 13th salary is prorated by months worked** (the owner, 2026-12-05). It is the monthly
  salary x the months employed in the year / 12, where a part month counts as its share of the
  calendar days (`calc.months_worked`, `calc.thirteenth_salary`). A full year earns exactly the
  monthly salary. It is paid by default in December, or on a leaver's line in the month of
  leaving. For example, someone who joins on 1 February at 8,000 gets 7,333.33 in December. A
  typed 13th salary still overrides it.
- **A leaver's PAYE estimate stops at the month of leaving.** `Employment.last_month` is the month
  of leaving in that tax year, and 12 otherwise. The cumulative estimate then counts the regular
  salary only up to that month, plus the prorated 13th salary until it is paid. (Before this, a
  leaver's last month projected nine or ten more months of pay, which made PAYE too low.) The
  method stays pending a professional's verification.
- **Net pay in parts.**
  - A net-pay payment covers one employee (`employee`) or everyone in the run not yet covered by
    a live net-pay payment. `covers` lists whom it pays (employee ids).
  - The database still allows one live payment per run for contributions and PAYE. Net pay may
    have several; the run is locked while a payment is prepared, so two payments cannot cover the
    same employee.
  - Preparing one is refused when:
    - the employee is already covered;
    - the employee is not in the run;
    - everyone is covered;
    - a one-employee payment is asked for contributions or PAYE (a check constraint as well).
  - Voiding a payment frees whom it covered.
  - A net-pay payment made before this has an empty `covers` and is read as covering the whole
    run, so no data migration is needed.
- **The employee ledger** credits net pay owed by the run as before. It debits each posted
  net-pay payment only to the employees it covers.

## Consequences
- Migration `payroll.0005` adds two nullable or defaulted columns and replaces a partial unique
  constraint. It is not applied to any deployed environment without the owner's approval.
- The 13th salary rule is the owner's choice; whether a contract or collective agreement says
  otherwise is for the owner or an adviser to check, and the line can be changed by hand.
- Weekly pay and unpaid leave within a month are not modelled.
