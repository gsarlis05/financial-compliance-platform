# ADR-0085: Provident fund, benefits in kind and personal deductions
Status: **Accepted** (#305) · Date: 2026-12-05

## Context
The sixth payroll issue covers what besides salary changes an employee's pay and tax: an
employer's provident fund, benefits in kind (a company car, for example), and the personal
deductions an employee declares for the year. The amounts and eligibility depend on the fund's
rules, the employment contract and the employee's own circumstances. Some limits appear only in
professional summaries, not in a primary source this project has read. Nothing may be invented.

## Decision
- **What is data on the employee, not a rule.** The provident fund's rates (employee and employer,
  fractions of the basic salary, 0 to 1) and the monthly value of benefits in kind are entered per
  employee. They come from the fund's rules and the contract; the app does not set them.
- **The provident fund** is worked out on the basic salary (salary + 13th salary, not overtime or
  bonuses) as a contribution line with code `PF` for each payer whose rate is above 0. The
  employee's part is deducted from net pay; the employer's part is a cost. In the run's entry each
  is a liability line (`PAYROLL-PF`). It is paid to the fund as its own payment kind,
  `PROVIDENT`; the `CONTRIBUTIONS` payment no longer includes it.
- **Deduction caps are versioned rule data.** Both 2025 and 2026 rule sets gain
  `contribution_deduction_cap` (0.2: all deductible contributions together, as a share of
  employment income) and `provident_fund_deduction_cap` (0.1: the employee's fund contributions,
  as a share of employment income). The sources are listed in the rule set. Like the rest of the
  set, these values are pending a professional's verification. A run pins them with the rest
  of the rule set (`as_refs`). Taxable income = income − (SI + GHS + the capped fund), with the
  total capped, and never below 0.
- **Benefits in kind** count in the month's employment income for tax: taxable income and the
  year's PAYE estimate. They are not paid in cash, so they are not in gross pay, net pay or the
  run's entry. Whether they are also in social insurance or GHS bases is unconfirmed. The rule
  set's `benefits_in_kind_bases` is empty, so they are in no contribution base. If a professional
  confirms otherwise, adding `INSURABLE`, `GHS` or `TOTAL` there changes this without code. The
  line stores the month's benefits (`payroll_pay_run_line.benefits`). Payslips and certificates
  show them below gross.
- **Personal deductions** (children, housing loan interest, rent, energy-saving upgrades, home
  insurance, other) are declared per employee and year as annual amounts. There is one per kind,
  above 0, in the new table `payroll_personal_deduction` (tenant isolation, composite tenant
  foreign key). Replacing a year's declaration is audited (`deductions.set`).
  - Their total comes off the year's taxable income estimate before the tax bands, never below 0.
    PAYE then follows the cumulative method as before.
  - The app does not decide eligibility or encode limits; the page says so. Runs already
    prepared keep what they used.
- **API.** Employees gain `provident_employee_rate`, `provident_employer_rate` and
  `benefits_in_kind`. There are new routes `GET`/`PUT .../employees/{id}/deductions?year=`, where
  `PUT` needs `payroll.manage`. The month view and run lines carry `benefits`, and the month view
  `annual_deductions`. Payments accept `PROVIDENT`.

## Consequences
- Migrations: `taxrules.0005` re-seeds the rule sets with the new keys (idempotent). `payroll.0006`
  adds the employee columns with defaults and a check constraint, `PayRunLine.benefits`, and the
  new table. None is applied to any deployed environment without the owner's approval.
- An employee without a fund, benefits or deductions is paid exactly as before.
- Not modelled: a fund's own ceilings or vesting, a benefit's valuation rules (the value is
  typed in), life insurance premiums and other deductions that depend on the policy, and the
  TD59 declaration form itself.
