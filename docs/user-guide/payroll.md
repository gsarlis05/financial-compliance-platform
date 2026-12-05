# User guide: payroll

**Bookkeeping → Payroll** keeps your employees, shows what a month's pay comes to, and prepares
the month's pay run for the books and its payments. Payslips, the employee ledger and the monthly
return figures follow.

> The payroll rates and the calculation are **pending verification by a professional**. The
> page says so, and lists where each rate comes from. Check the figures before you pay. Nothing is
> submitted to Social Insurance, the HIO or the Tax Department.

## Employees
**Add employee**: number, name, starting date, monthly salary, social insurance no., tax ID
(TIC), whether they are paid a 13th salary, and whether the employer is exempted from the Holiday
Fund for them. **Correct** changes any of these; the change is recorded in the audit trail. An
employee who leaves gets a leaving date; employees are never deleted.

Only people with payroll access see salaries: owners, partners, finance managers and accountants
(reviewers can see but not change). Read-only members cannot.

## A month's pay
Open an employee, choose the month, and enter any overtime, bonus or 13th salary paid. The table
shows:

| Item | Paid by | Base |
|---|---|---|
| Social insurance | employee and employer | earnings up to the monthly ceiling |
| General Healthcare System (GHS) | employee and employer | all earnings, up to the yearly cap |
| Social Cohesion Fund | employer | all earnings |
| Redundancy Fund, Human Resource Development | employer | earnings up to the monthly ceiling |
| Holiday Fund | employer, unless exempted | earnings up to the monthly ceiling |
| Income tax (PAYE) | employee | taxable income, spread over the tax year |

then the net pay and the cost to the employer. Income tax is worked out for the whole tax year
and spread over its months, so a bonus is taxed at the employee's yearly rate. The earlier months
of the year come from the pay runs; a month without a pay run is taken as paid at the monthly
salary, and the page says which months.

Open **Rule set …** under the table to see the rates used and their sources.

## Pay runs
The **Pay runs** tab lists the months prepared, with gross, net, the cost to the employer and the
journal entry with its status.

1. **New pay run**: choose the month (and a pay date; by default the last day of the month) and
   **Preview**. Every employee employed in the month is listed at their monthly salary, with the
   13th salary in December for those who are paid one. Change salary (a part month), overtime,
   bonus or 13th salary on any line and **Recalculate**.
2. The preview shows the journal entry it will prepare: salaries (6000) and employer
   contributions (6010) as expenses; net pay, PAYE and each contribution owed in payroll
   liabilities (2140).
3. **Prepare the draft entry**. The entry is approved and posted like any other; nothing is
   posted by the pay run itself.

A month has one pay run. To redo it, void or reject its draft (or reverse it once posted), then
prepare the month again; the earlier run stays in the list, greyed out.

## Payments
Once the run's entry is posted, open the run: **Net pay**, **Contributions** (employee and
employer, all funds) and **PAYE** can each be paid once. Choose the bank account and the date and
**Prepare the payment**: a draft entry that takes the amount out of payroll liabilities and the
bank account. Approve and post it as usual. Nothing is sent to the bank, Social Insurance or the
Tax Department.
