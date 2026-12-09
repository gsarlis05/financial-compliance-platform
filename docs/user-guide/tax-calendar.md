# Tax calendar

**Reports → Tax calendar** lists the tax due dates that come from your computations:
- **VAT:** the return for each VAT period, and the payment of each finalised or filed return
  (its Box 5 when payable);
- **Payroll:** the contributions (social insurance and the other contributions paid to the
  authorities, not the provident fund) and the PAYE of each posted pay run;
- **Corporate tax:** the provisional instalments and the final payment of the last and the
  current tax year.

## Where each due date comes from
Every due date comes from a rule with its source. The **Due date from** column shows the rule
and links to its source, with the page or paragraph.

**A date without a readable source is shown as "Not known"**, with the reason. The platform never
fills in a date from memory. Today this applies to the VAT and payroll dates: their official
sources could not be read from the development environment. For a VAT return, you can enter the
date you know on the VAT return (**Due date**). The calendar then uses it and labels it *Entered
on the VAT return*.

Corporate tax dates come from the corporate tax rules (**Setup → Tax rules**). The amount is the
income tax paid that month in the latest published projection, marked *Forecast*. Without a
published projection, no amount is shown.

## Done and paid
- **VAT return:** *Filed* once you mark the return filed.
- **VAT payment:** *Paid* when a posted entry pays it. The entry is dated after the period and
  debits the output VAT account with the settlement code (SETTLE) by exactly the amount payable.
  The prepared settlement entry does not count, nor does a payment that was reversed. A refund
  or nil return shows *Nothing to pay*.
- **Payroll:** *Paid* when the pay run's payment of contributions or of PAYE is posted.
- **Corporate tax:** *Paid* when a corporate tax payment entered by hand, with the same due date,
  is marked paid (see [tax payments](obligations-and-loans.md#tax-payments)).

The calendar is worked out from the computations each time it is opened, so it always matches
them. Opening it again never adds an item twice. An amended VAT return replaces its period's
items.

## Reminders
Opening the calendar checks for reminders. An item with a known date raises an
[alert](alerts.md):
- a warning when it falls due within 7 days;
- a critical alert once it is overdue;
- nothing more once it is filed or paid.

Alerts, and their emails, name the obligation and the date, never an amount.

## Tax payments entered by hand
The tax payments you entered by hand stay as they are and are listed below the calendar. Enter or
change them under **Cash & planning → Commitments**. The cash forecast uses those, not the
calendar's items.
