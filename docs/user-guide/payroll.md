# User guide: payroll

**Bookkeeping → Payroll** keeps your employees, shows what a month's pay comes to, prepares the
month's pay run for the books and its payments, prints payslips and shows the figures for the
monthly returns. The employee ledger is in **Reports → Ledgers**.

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
   13th salary (for the months worked) in December, or in a leaver's last month, for those who
   are paid one. Change salary, overtime, bonus or 13th
   salary on any line and **Recalculate**.
2. The preview shows the journal entry it will prepare: salaries (6000) and employer
   contributions (6010) as expenses; net pay, PAYE and each contribution owed in payroll
   liabilities (2140).
3. **Prepare the draft entry**. The entry is approved and posted like any other; nothing is
   posted by the pay run itself.

A month has one pay run. To redo it, void or reject its draft (or reverse it once posted), then
prepare the month again; the earlier run stays in the list, greyed out.

### Joiners and leavers
An employee who starts or leaves during the month is paid for the calendar days employed: the
monthly salary × days employed ÷ days in the month, rounded to the cent. For example, someone
leaving on 10 April at 3,000 a month is paid 1,000.00 (10 of 30 days). The line shows "10 of 30
days", and so does the payslip. You can still change the salary on the line.

The **13th salary** is for the months worked in the year: the monthly salary × months worked ÷
12, a part month counting as its share of the calendar days. It is paid in December, or with a
leaver's last month. Someone who joined on 1 February at 8,000 a month gets 7,333.33. For a
leaver, PAYE is worked out on the year up to the month of leaving.

### Provident fund, benefits in kind and personal deductions
On the employee, **Provident fund, employee rate** and **employer rate** are fractions of the
basic salary as the fund's rules set them (0.05 is 5%; leave 0 when there is no fund). The fund
is worked out on the salary and the 13th salary, not on overtime or bonuses. The employee's part
comes off net pay, and the employer's part is a cost. For tax, the employee's fund contributions
count up to 10% of the month's income, and all deductible contributions together up to 20%. These
limits are part of the rule set and pending verification.

**Benefits in kind a month** (a company car, for example) is a value you enter. It is taxed with
the pay but not paid in cash. It is not in gross or net pay or in the entry, and no contributions
are charged on it until a professional confirms otherwise. Payslips and certificates show it below
gross.

**Personal deductions** for a year (children, housing loan interest, rent, energy-saving
upgrades, home insurance, other) are declared under the employee's month view. Their total comes
off the year's income before the tax bands, so PAYE is lower from the next run. Whether each is
allowed and its limit is for you to check: the app records what you enter and does not decide
it.

### Rules revised since the run was prepared
A posted run keeps the payroll rules it was prepared with. If a new version of the payroll rules
covering its month is recorded afterwards, the run shows **Rules revised since this was
prepared**, with the version, the date it applies from and its source. The run's figures never
change. Check with your adviser whether a correction is needed.

## Payments
Once the run's entry is posted, open the run. **Contributions** (employee and employer, except
the provident fund), **Provident fund** (when anyone in the run has one) and **PAYE** are each
paid once. **Net pay** can be paid in parts: under **Whose**, choose
one employee to pay their net pay alone (a leaver's final pay, for example), or everyone not yet
paid. Each net-pay payment says whose net pay it is, and the employee ledger shows each
employee's own payment. Choose the bank account and the date and
**Prepare the payment**: a draft entry that takes the amount out of payroll liabilities and the
bank account. Approve and post it as usual. Nothing is sent to the bank, Social Insurance or the
Tax Department.

### SEPA file
Each live net-pay payment has a **SEPA file** link: an XML credit transfer file
(`pain.001.001.03`) with one transfer per employee it pays, their net pay, to the IBAN on the
employee, from the IBAN of the bank account, on the payment's date. Upload it to your bank's
online banking yourself; the app makes no payment. Enter the employees' IBANs (and the bank
account's) first; a missing one is named. Downloading it again gives the same file, so a bank that
checks for duplicates will refuse a second upload. Try a first file with your bank before relying
on it.

## Payslips
Open a pay run: **Payslips (PDF)** gives one page per employee; **PDF** on an employee's line gives
theirs alone. They are in the language you use the platform in (English or Greek). A payslip shows
what the pay run recorded: earnings, the employee's contributions with base and rate, PAYE and net
pay; the employer's contributions for information; and the year to date from the pay runs of the
year. It names the rule set used and, until a professional verifies the rates, says so.

### E-mailing payslips
Once a run is posted, **E-mail payslips** lists its employees with their e-mail address. Choose
whom (or **Choose all with an address**), then **E-mail N payslips…**. The next step names every
address; nothing is sent until you press **Send now**. Each employee gets only their own payslip as
a PDF attachment, and the message itself has no amounts. The list shows when each was sent, or why
it was not; you can send again. Every send is recorded in the audit trail.

## Monthly figures
The **Monthly figures** tab shows, for a month's pay run, per employee and in total: gross and
insurable earnings, social insurance and GHS of the employee and of the employer, Social Cohesion,
Redundancy, HRDF and Holiday Fund, and PAYE. These are the figures the monthly Social Insurance and
income tax returns ask for. **Print (PDF)**, **Excel** and **CSV** export them. Nothing is
submitted: you or your adviser enter them in the authorities' systems. The page says whether the
run's entry is posted.

## Year end
The **Year end** tab adds up a year's pay runs (those not cancelled, reversed or rejected):
- **per employee**, the year's gross and insurable earnings, contributions, funds and PAYE, and
  the number of months paid;
- **per month**, each pay run's totals with its entry and status.

Both have the same totals. These are the figures for the employer's annual return (TD7). **Print
(PDF)**, **Excel** and **CSV** export them.

**Certificates (PDF)** gives an annual certificate for each employee, one page each, or for the
employee chosen under **Certificate of**. A certificate shows the employer, the employee and their
months paid, emoluments by kind, contributions, PAYE and net pay, and the employer's contributions
for information. It has the figures for the employee's certificate of emoluments (TD63), but it
is not the official form.

Nothing is submitted. If a month's pay run is not yet posted, the figures and the certificates
say so.

## Employee ledger
**Reports → Ledgers → Employee ledger** lists, for any period, each employee's net pay owed (by a
posted pay run) and paid (by a posted net-pay payment), with the running balance still owed (Cr).
Choose one employee under **Show**, or all. Print and export as for the other ledgers.
