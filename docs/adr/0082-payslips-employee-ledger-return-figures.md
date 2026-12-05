# ADR-0082: Payslips, the employee ledger and the monthly return figures
Status: **Accepted** (#299) · Date: 2026-12-05

## Context
ADR-0080 and ADR-0081 added employees, the monthly calculation, pay runs, their posting and
payments. The third payroll issue asks for payslips (PDF, English and Greek), an employee ledger
in Reports → Ledgers, and the monthly figures for the Social Insurance and income tax returns,
shown and exported and never submitted (owner, 2026-12-05). The project's rules: nothing is
submitted to an authority; figures come from recorded data, never recalculated for display; the
rates are pending a professional's verification and every output says so.

## Decision
- **Everything reads the pay run lines** (ADR-0081), which pin what was paid and the rule set
  used. Nothing is recalculated, so a payslip, the ledger and the return figures agree with the
  posted entry.
- **Payslips** (`payroll/payslips.py`, ReportLab, the bundled Latin and Greek font): one A4 page
  per employee of a run, or one employee's page. Each page shows:
  - earnings;
  - the employee's contributions with base and rate, PAYE and net pay;
  - the employer's contributions and the cost, for information;
  - the year to date from the live runs of the same tax year up to the month;
  - the rule set, with "pending verification" until it is verified.

  Each download is audited (`payroll.exported`).
- **Employee ledger** (`payroll/reports.py`) uses the same book layout as the other ledgers
  (`fcp.core.export.book`, ADR-0079), so the page, PDF, Excel and CSV are one renderer:
  - a posted run credits each employee with their net pay, with gross, contributions and PAYE
    beside it;
  - a posted net-pay payment debits it;
  - the balance (Cr) is what is still owed, and the opening balance is everything before the
    period;
  - only posted entries count, as in the books.

  It is served by payroll at `/payroll/ledger` (permission `payroll.read`, not `reports.read`,
  because it shows pay). The ledger module's new public `book_out` returns it in the same shape,
  so the Ledgers page shows it as another tab. It has no per-posting view.
- **Monthly return figures**: for the month's live run, per employee (code, name, social
  insurance no., TIC) and in total:
  - gross and insurable earnings;
  - social insurance and GHS of the employee and of the employer;
  - the employer's funds (Social Cohesion, Redundancy, HRDF, Holiday Fund);
  - PAYE.

  The figures use the same book layout and exports. The note names the run's entry and its
  status, says the figures are never submitted, and says whether the rates are verified.
- **Text** for both languages is data (`payroll/report_text.json`), like the ledger's.

## Consequences
- The owner or an adviser enters the figures in the authorities' systems; the platform never
  submits them (CLAUDE.md non-negotiable).
- When the rate review (`CY:PAYROLL`) is completed and a rule set is marked verified, the notices
  disappear from new outputs; earlier runs keep the status they were prepared with.
- Not covered: the annual employer return (IR7) and employee certificates (TD63), payment files
  for the bank, e-mailing payslips.
