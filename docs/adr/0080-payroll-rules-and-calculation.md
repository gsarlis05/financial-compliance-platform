# ADR-0080: Payroll: employees, dated Cyprus payroll rules and the monthly calculation
Status: **Accepted** (#297) · Date: 2026-12-05

## Context
The owner asked for a payroll system with an employee ledger (2026-12-05): employees, monthly pay
runs, payslips, posting, payments and the monthly figures for the returns, with salary, overtime,
bonus, 13th salary, social insurance, GHS, PAYE, Social Cohesion, Redundancy, HRDF and Holiday
Fund. Nothing is submitted. The project's rules: money is `Decimal`; tax rules are versioned data;
regulations and citations are never invented; nothing is relied on before a professional checks
it (ADR-0043). This ADR covers the first of three issues (#297); pay runs and posting (#298) and
payslips, the employee ledger and the return figures (#299) follow.

## Decision
- **Payroll rule sets as reference data** (`taxrules_payroll_rule_set`, global, read-only for the
  runtime role), like the corporate tax rule sets: one row per jurisdiction and window of days,
  seeded from `taxrules/data/cy_payroll.json`; windows never overlap (trigger); each set has its
  sources and `verified` stays false until a professional confirms it (review subject
  `CY:PAYROLL`, pending). `parameters` holds the contributions (payer, rate, base), the insurable
  earnings ceiling, the GHS annual cap and the income tax bands; it is checked on every read.
- **Seeded sets** (pending verification, from professional summaries cited in the data):
  `CY:PAY:2025` and `CY:PAY:2026`. Social insurance 8.8% employee and 8.8% employer on insurable
  earnings up to the monthly ceiling (EUR 5,551 in 2025, 5,742 in 2026); GHS 2.65% and 2.90% up
  to EUR 180,000 a year; Social Cohesion Fund 2% on all earnings; Redundancy Fund 1.2%, HRDF 0.5%
  and Holiday Fund 8% (unless the employer is exempted) on insurable earnings; PAYE bands 0% to
  19,500, then 20/25/30/35% (2025) and 0% to 22,000, then 20/25/30/35% to 32,000/42,000/72,000
  (2026 reform). The 2026 reform's new family and housing deductions are not applied.
- **`payroll` module**: employees (RLS, never deleted; a leaver gets a leaving date) with monthly
  salary, 13th salary, Holiday Fund exemption, social insurance no. and tax ID. New permissions
  `payroll.read` and `payroll.manage`: salaries are not visible to every reader of the books
  (accountants, finance managers, partners and owners; reviewers can read).
- **The calculation** (`payroll/calc.py`, pure): gross = salary + overtime + bonus + 13th; each
  contribution is base x rate rounded half up to the cent; the 13th salary is insured as a period
  of its own up to the monthly ceiling (to be checked); PAYE is cumulative over the tax year: the
  year's taxable income (gross less the employee's social insurance and GHS) is estimated from the
  months paid, this month and the rest of the year at the regular salary (plus a 13th salary to
  come); its tax is spread in proportion to the taxable income paid, and this month's PAYE is the
  tax due to date less what was withheld. Over a year the PAYE adds up exactly to the tax on the
  year's taxable income (property test).
- **Screens:** Bookkeeping -> Payroll: employees, add and correct, and a month's pay of one
  employee (contributions with base and rate, PAYE, net, cost to the employer), with the notice
  that the rates are pending verification and the rule set's sources. Until pay runs exist, the
  earlier months of the year are assumed paid at the monthly salary.

## Consequences
- A new year's rates are a data change with its sources, reviewed in a PR; stored results (pay
  runs, #298) pin the rule set's id and values, so a later change never alters them.
- Weekly-paid employees, part-month proration, benefits in kind, provident funds and the
  reform's personal deductions are not modelled yet.
