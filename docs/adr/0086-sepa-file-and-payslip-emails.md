# ADR-0086: SEPA file of net pay and payslips by e-mail
Status: **Accepted** (#306) · Date: 2026-12-08

## Context
The seventh payroll issue (the owner's choice, 2026-12-05) has two parts. The first is a SEPA
credit-transfer file of a pay run's net pay, for the owner to upload to the bank; the app initiates
no payment. The second is e-mailing payslips to employees, with each send confirmed by the user.
Both carry personal data (IBANs, pay) out of the app, so each happens only on a user's action and
is recorded.

## Decision
- **Employee details.** An employee gains an `iban` (no spaces, in capitals; the check digits are
  verified by the banking module's validator, now public as `banking.api.valid_iban`) and an
  `email`. Both are optional.
- **The SEPA file** (`GET .../runs/{run}/payments/{payment}/sepa`, `payroll.manage`):
  - Format: ISO 20022 `pain.001.001.03`. It is a widely used version for
    SEPA credit transfer files; whether the owner's bank wants a later version (`.001.09`) is to be
    checked with the bank, and supporting it is a follow-up.
  - Scope: only a live net-pay payment, and only for an entity whose currency is the euro.
  - Debtor: the entity's legal name and the IBAN of the bank account the payment was prepared
    from (`banking.api.bank_account_iban`). The agent is `NOTPROVIDED`: IBAN-only, no BIC.
  - Payment information: one batch booking with service level `SEPA`, category purpose `SALA`,
    the payment's date as the requested execution date, and charges `SLEV`.
  - Transfers: one per employee the payment covers with net pay above zero. Each has the
    employee's IBAN and name, the net pay in EUR, purpose `SALA`, end-to-end id
    `SAL-YYYYMM-<employee code>` and remittance text "Salary MM/YYYY <entity>".
  - The number of transfers and the control sum are in both the header and the payment
    information. The transfers must add up to the payment's amount, or the file is refused.
  - Text uses the SEPA Latin character set. Accents are taken off, Greek is transliterated
    letter by letter, any other character becomes a space, and the length limits apply.
  - The message id is derived from the payment, so downloading the file twice gives the same id;
    a bank that checks duplicates refuses the second upload.
  - It is refused, naming what is missing, when an employee in it has no IBAN or the bank account
    has none. Each download is audited (`payroll.exported`).
- **Payslips by e-mail**:
  - Routes:
    - `GET .../runs/{run}/payslip-emails` lists the run's employees, their address and the
      latest attempt.
    - `POST` sends to the chosen `employee_ids` and requires `confirm: true`.
    - Both need `payroll.manage`.
  - Only for a run whose entry is posted. Every chosen employee must be in the run and have an
    address, or nothing is sent.
  - Each employee gets their own payslip only, as a PDF attachment, in the chosen language. The
    message body names the month and the employer and has no amounts.
  - Every attempt is a `payroll_payslip_email` row (address, language, status `SENT`/`FAILED`, the
    error, who sent it). The table has FORCE RLS and composite tenant keys. Each attempt is
    audited (`payroll.payslip.emailed`). A failure is shown and can be sent again.
  - Sending is synchronous through Django's configured mail backend (Mailpit locally); up to 200
    employees per send.
- **The page** shows a SEPA file link on each live net-pay payment. For a posted run it lists the
  employees to choose; a second step names every address and asks the user to confirm before
  anything is sent.

## Consequences
- Migration `payroll.0007` adds two blank-defaulted columns and the new table; it is not applied
  to any deployed environment without the owner's approval.
- Payslip attachments are not password-protected: e-mail is as private as the employee's
  mailbox. Protecting the PDF (and with which password) is for the owner to decide.
- The file is not validated against the ISO schema in CI (the XSD is not vendored); its structure
  is tested element by element. The owner should try a first file with the bank before relying on
  it.
