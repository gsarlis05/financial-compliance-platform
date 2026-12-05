# ADR-0083: Payroll year end: annual figures and employee certificates
Status: **Accepted** (#303) · Date: 2026-12-05

## Context
ADR-0080 to ADR-0082 cover employees, the monthly calculation, pay runs, posting, payments,
payslips, the employee ledger and the monthly return figures. The owner chose four more payroll
issues (2026-12-05). The first is the year end: the figures for the employer's annual return and
an annual certificate per employee.

The Tax Department now calls these the employer's return **TD7** (formerly IR7) and the
certificate of emoluments **TD63** (formerly I.R.63). TD7 is moving to the Tax For All (TFA)
portal. The current forms' box layouts could not be checked: the Tax Department's form links now
redirect to its portal. The project never invents regulations, and nothing is submitted.

## Decision
- **Everything adds up the year's live pay runs** (`payroll/yearend.py`): runs not cancelled
  whose entries are not void, rejected or reversed (ADR-0081), with lines as recorded. Nothing is
  recalculated. A month whose entry is not yet posted is included and named.
- **Annual figures** use the book layout (`fcp.core.export.book`), so the page, PDF, Excel and CSV
  share one renderer. They have the same columns as the monthly return figures (ADR-0082), plus
  the number of months paid:
  - per employee, the year's totals;
  - per month, the run's totals with its entry and status, so the year can be checked against
    the monthly returns and payments. Both sections have the same totals.
- **Annual certificates** (ReportLab, en/el) give one A4 page per employee, or one employee's
  page. Each page shows:
  - the employer (name, registration number);
  - the employee (numbers, employment dates, months paid);
  - emoluments by kind and the total;
  - the employee's contributions, PAYE, total deductions and net pay;
  - the employer's contributions, for information;
  - the rule sets used, with "pending verification" until they are verified.
- **Labels are ours, not the forms'.** Every output names TD7 and TD63 as what the figures are
  for. It also says that it is not the official form, that the box numbers are not reproduced,
  and that nothing is submitted. When the owner provides the current forms or the guide, the box
  numbers can be added as labels.
- **Routes:**
  - `GET .../payroll/annual` and `.../payroll/annual/export` (pdf, xlsx, csv);
  - `GET .../payroll/certificates` (`year`, optional `employee_id`).

  All need `payroll.read`. Every export is audited (`payroll.exported`, subjects
  `payroll_annual` and `payroll_certificates`).
- **Wider books print legibly:** in the shared PDF renderer, column headers are wrapping
  paragraphs in a 7 pt bold font with tighter padding, so many-column books (the monthly and
  annual figures) no longer overlap their headers.

## Consequences
- The owner or an adviser enters the figures in TFA and hands employees their certificates; the
  platform never submits anything.
- The year's figures change only if a run is added, voided or corrected (by reversal). A
  certificate states which months were not yet posted when it was made.
- Not covered: benefits in kind, provident funds and personal deductions (#305); part-month pay
  (#304). Once those exist, the certificate shows them.
