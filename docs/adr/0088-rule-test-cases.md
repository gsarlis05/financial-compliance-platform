# ADR-0088: Test cases attached to rule versions
Status: **Accepted** (#315; brief 28, M9-2) · Date: 2026-12-08

## Context
ADR-0004 requires test cases for every rule version, including official worked examples. Until
M9 the rules were checked by hand-worked tests inside the test suite. Those tests were not
attached to the version they checked, and they could not be listed next to the rules or shown to
the owner. ADR-0087 introduced the registry of rule versions. AC-R3 asks that every case run in
CI against the version it names, and that a changed rule value which breaks a case fails CI.

## Decision
- **Case files** sit next to the rule data they test:
  - `ledger/vat/cases/`;
  - `tax/data/cases/`;
  - `taxrules/data/cases/payroll/`;
  - `taxrules/data/cases/corporate_tax/`.

  They follow `rules/data/case.schema.json`, which is generated from the case model; a test keeps
  it current. A case has:
  - an id, a pack, a version and a title;
  - a tag: `OFFICIAL_EXAMPLE`, `CURATOR` (worked by hand) or `REGRESSION` (an earlier result a
    person checked);
  - a source, with a locator required for an official example;
  - the inputs, and only the outputs it checks, with amounts as strings.
- **Runners** are registered by the module that computes with the rules:
  - `ledger`: the code's treatment, rate and category;
  - `tax`: the boxes a VAT line goes to;
  - `payroll`: a month's payslip, or the income tax on a year's income;
  - `projections`: a tax year through the engine's `TaxBook`.

  The module that owns the data registers the case directory. `rules` imports neither (ADR-0087's
  import contract).
- **No database.** Runners read the rule data as the files state it (`payroll_rules_from_data`,
  `rule_sets_from_data`). The cases can therefore run anywhere CI runs, and run against the
  data a change is about to ship. The files are what migrations seed, and ADR-0087 refuses a
  seeded definition that differs from a registered one.
- **Outcomes:** `PASSED`, `FAILED`, `ERROR` (the case could not run: an unknown version, a
  missing runner) and `KNOWN_DISAGREEMENT`. The last is an official example the current rules do
  not reproduce, with the reason (M9-3). It must keep failing: a known disagreement that starts to
  agree is reported as a failure, so the record is updated rather than going stale.
- **Where the cases run:**
  - in CI, as the step `manage.py run_rule_cases` (`make rule-cases`) and in the test suite;
  - in the prove-gates job, which changes the 2026 employee Social Insurance rate in a copy of the
    data and requires the command to fail.
- **Screen.** Setup → Rules and sources shows each version's case counts, and every case with
  its source, result and any difference. The cases are run on each request (`GET .../rules/cases`).
- **Pure moves.** The four payroll tests that checked rule values (the 3,000 and 8,000 months,
  the 2025 bands, the band slices) became cases and left `test_calc.py`. Tests of the engine's
  behaviour stay as tests.

## Consequences
+ A rule change that breaks a worked example cannot reach `main`, and the gate is proven to fire.
+ M9-3 adds the Tax Department's worked examples as `OFFICIAL_EXAMPLE` cases with their pages.
− The VAT code cases check the catalogue's stated rates, which are not yet traced to the law
  (shown as such in their source); M9-3 replaces them with cited ones where it can.
− Cases test the rules as their files state them; an entity's own corrections (ADR-0072) are not
  cases.

## Alternatives considered
- **Keep the cases as pytest tests:** they would not be attached to versions, could not be shown,
  and could not carry a source.
- **Run the cases against the database:** the prove-gates job has no database, and the files are
  the source of what is seeded.
