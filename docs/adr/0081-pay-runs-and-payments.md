# ADR-0081: Pay runs, their posting and payments
Status: **Accepted** (#298) · Date: 2026-12-05

## Context
ADR-0080 added employees, the dated payroll rule sets and the monthly calculation. The owner
asked for monthly pay runs that post to the books and are then paid (2026-12-05). The project's
rules: posted entries are immutable (corrections by reversal); double entry always balances;
nothing posts without the entity's normal approval; nothing is submitted anywhere.

## Decision
- **A pay run is one month of one legal entity** (`payroll_pay_run`), with one line per employee
  (`payroll_pay_run_line`): salary, overtime, bonus, 13th salary, each contribution with its
  base, rate and amount, taxable income, the GHS base, PAYE and net pay. The run pins the rule
  set it used (`rules`, its id and values) so later corrections to the data do not change it.
- **Defaults**: every employee employed in the month at the monthly salary, and the 13th salary
  in December for those paid one. Each line can be edited (salary for a part month, overtime,
  bonus, 13th salary) before preparing; the preview recalculates and saves nothing.
- **Year to date from the runs.** Cumulative PAYE and the GHS cap need the employee's earlier
  months of the tax year: they are taken from the live runs of the year. A month without a run
  (before the payroll was kept here) is assumed paid at the monthly salary, and the preview and
  the month view say which months were assumed.
- **Posting through the ledger's public interface**: preparing a run creates one **draft**
  journal entry, dated the pay date (default: the last day of the month), that follows the
  normal approval and posting. This module never posts:

  | Account | Debit | Credit | Reference |
  |---|---|---|---|
  | 6000 Salaries and wages | gross pay | | |
  | 6010 Employer contributions | employer's contributions | | |
  | 2140 Payroll liabilities | | net pay | `PAYROLL-NET` |
  | 2140 Payroll liabilities | | PAYE | `PAYROLL-PAYE` |
  | 2140 Payroll liabilities | | each contribution (employee + employer) | `PAYROLL-<CODE>` |

  It balances by construction: gross + employer = net + PAYE + all contributions. The accounts
  are found by code in the entity's chart; a chart without them gets a clear error.
- **One live run a month** (partial unique index). A run whose entry is voided, rejected or
  reversed is cancelled when the month is prepared again; the old run is kept. A run with live
  payments cannot be replaced until they are reversed or voided.
- **Payments**: once the run's entry is posted, its net pay, contributions and PAYE are each
  prepared once (`payroll_pay_run_payment`, partial unique index per kind) as a draft entry from
  an active bank account: Dr 2140 (one line per reference, so the liability clears line by
  line), Cr the bank account's ledger account. A payment whose entry ended can be prepared again.
  The bank account comes through a new public function of `banking` (`active_bank_account`).
- **History in the database**: RLS FORCE and composite tenant keys on the three tables; runs and
  payments are never deleted and can only be cancelled, once (trigger); run lines are
  append-only (trigger and the runtime role's grants).

## Consequences
- The payroll liabilities account shows what is owed by reference (net pay, PAYE, each fund);
  paying them clears it.
- Payslips, the employee ledger and the monthly return figures (#299) read the run lines.
- The rates stay pending verification; every run records the rule set it used and whether it
  was verified.
- Not covered: weekly pay, proration rules, benefits in kind, provident funds, paying one
  employee's net pay separately, and payment files for the bank.
