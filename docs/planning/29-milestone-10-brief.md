# 29 — Milestone 10 Implementation Brief: corporate tax computation, SDC, IR4 data, IFRS statements

Status: **PROPOSED, awaiting the owner's approval** (questions in §7). Nothing in it is built until
the owner approves it.

Backlog: [08 §Phase 4](08-implementation-backlog.md) (M10). Specification:
[06](06-regulatory-rules-engine-spec.md) (approved 2026-11-03), ADR-0004 and the Milestone 9
decisions ([brief 28](28-milestone-9-brief.md), ADR-0087 to ADR-0091). Builds on the corporate tax
rule sets (ADR-0043), the projection engine's tax book (M6F-5, #150), fixed assets and capital
allowances (M6F-3), the year-end close (M2-9), the management statements (M2-8) and the
IFRS-based taxonomy (M2-6). Epic: #85.

Starting point: `main` after Milestone 9 (#336). M10 needs no AWS resource, submits nothing to the
Tax Department or anyone else, and creates nothing outside the repository and the local database.

## 1. Where M10 starts
The backlog's M10 line is: *`CY.CIT` (2025/2026 boundary), `CY.SDC`, IR4 preparation data;
projections use the CIT pack for tax expense; IFRS statements with notes scaffolding; iXBRL if
required.* Part of it is already built, in other shapes:

| Backlog item | Built so far | Gap |
|---|---|---|
| `CY.CIT` with the 2025/2026 boundary | Rule sets `CY:CIT:2020` (12.5%, five-year losses) and `CY:CIT:2026` (15%, seven-year losses) with instalment and final-payment dates and sources; in the M9 registry, with test cases; owner-checked, not professionally verified | The rule sets hold the rate, losses and dates only. Nothing lists which adjustments turn accounting profit into taxable profit. How the seven years apply to losses from before 2026 is not confirmed (#154). |
| Projections use the CIT pack | **Done** (M6F-5): the tax book accrues current tax year-to-date, provisional instalments, the final payment and deferred tax (IAS 12) from the rule sets | Nothing |
| Corporate tax of an actual year | The projection takes the books' actual months up to the cut-over | **No tax computation for a closed year.** Nothing records taxable profit, the adjustments and their evidence, the losses by year, or the tax due less instalments paid. Nothing is signed off. The tax entry is made by hand. |
| Provisional tax | Instalment dates are in the calendar (M9-6); the amount comes from a projection | The estimate the company declares, and its revisions, are not recorded. Instalment payments are matched by hand. |
| `CY.SDC` | A manual tax payment kind `SPECIAL_DEFENCE` (M3-5); payroll computes the employee and employer contributions it needs | **No SDC rule data, computation or calendar items** for a company |
| IR4 preparation data | Nothing | No computation laid out for the return; the official form has not been read |
| IFRS statements with notes | Management statements: P&L, balance sheet, indirect cash flow, with checks, comparatives and the IFRS-based taxonomy `IFRS_SME_CY@1.0`; report packs (M8) | Not statutory. There is no statement of changes in equity, no notes, no directors' approval and no versions. Which framework applies (full IFRS as adopted by the EU, or other options for small companies) has not been confirmed (doc 00). |
| iXBRL | Nothing | No requirement for the platform's users has been sourced (see D6) |
| CY VAT official examples (M9-3, #316) | Carried forward from M9 at the owner's decision (2026-12-24) | Blocked on a readable copy of the Tax Department's VAT guide |

So M10 is mainly **the corporate tax computation of an actual year** and **statutory financial
statements**, plus SDC and the IR4 layout once their sources are readable.

## 2. Rules carried from the approved specification and Milestone 9
- **Never invent a regulation, a rate, a date, a form box or a citation.** A value enters the rule
  data only with a source that was read, its URL and a locator. A value without a readable source is
  not entered; the gap is named on the screen and in the M10 report.
- **Same inputs and the same rule version give the same output, for ever.** A computation pins
  the rule versions and their hashes (M9-1), and the "rules revised since" flag covers it (M9-5).
- **The engine never guesses** (spec 06 §2). Any case the rules cannot decide (a transitional
  provision, whether an item is deductible, whether income is exempt) stays open until a person
  records a **judgment** (M9-4 extended to tax computations).
- **A check by the owner is not a professional verification** (ADR-0071).
- **Earlier figures never change.** A final computation or approved set of statements is
  immutable. A correction is a new version that supersedes it, as with VAT returns and report
  packs.
- **Nothing is submitted**, and no audit opinion is issued. The platform prepares; the owner or
  their accountant files and signs. Statements carry "Prepared for the directors' approval; not
  audited" until approved, and an approved set is still not an audit report.
- **Double entry always balances; posted entries are immutable.** Tax entries are prepared as
  draft journals; a person posts them.
- **No LLM** in any M10 path.

## 3. Defaults proposed (the owner can change any of them)
| Question | Proposed default |
|---|---|
| **Sources — D1** | Corporate tax adjustments, SDC, the IR4 form and the statutory framework all need primary sources. gov.cy refuses automated downloads from the development environment (403, M9), so **the owner adds PDFs of the documents** to the repository (`docs/sources/`, public documents only), recorded in the source library with their SHA-256. Without them, the item is built with its data empty and its gaps named, as with the VAT and payroll due dates in M9. |
| Tax computation (M10-2) | A **corporate tax computation** per entity and tax year, from the closed (or closing) books: accounting profit before tax → **adjustments** → taxable profit → **losses** used by the year they arose → chargeable income → tax at the year's rate → less provisional tax paid → balance due or refundable. Adjustments come from three places: **account mappings** (e.g. depreciation added back, from the asset register), **capital allowances** (from the register, M6F-3), and **manual adjustments** with a category, reason, evidence and approval (as VAT box adjustments). Lifecycle **Draft → Reviewed → Final**, preparer ≠ reviewer (self-approval labelled in a one-person workspace, ADR-0055), immutable when final, amendments as new versions. It reads the books through the reporting gateway; the projection engine's tax book stays as it is, and a test shows both give the same tax on the same figures. |
| Adjustment categories (M10-1) | The adjustment **categories** (non-deductible expense kinds, exempt income kinds, etc.) become sourced rule data per rule set, with their treatment. Only categories whose treatment comes from a readable source are entered. Any other amount is a manual adjustment with a **judgment** (M9-4), never a built-in rule. |
| Losses register (M10-2) | Losses are kept **by the year they arose**, carried from one final computation to the next. Opening losses for the first year on the platform are entered once with evidence. The pre-2026 losses question (#154) is a **judgment hook**: until a sourced rule or an approved judgment exists, the computation uses the five years that applied when the loss arose, and labels it. |
| Provisional tax (M10-3) | Record the company's **declared estimate** of taxable income per year and its revisions (date, amount, reason); the instalments due follow the rule set's dates and shares. The tax calendar uses the declared amounts instead of the projection where one exists. The underestimation charge is entered only from a readable source. |
| Tax entries and payments (M10-4) | At final, the computation **prepares draft journals**: current tax expense against corporate tax payable, and the deferred tax movement on the differences the tax book already models (IAS 12). A person reviews and posts them. A payment posted against the corporate tax payable account, with the tax year as its reference, matches the instalment or final item **automatically**, which replaces the M9 match by hand. |
| `CY.SDC` (M10-5) — **D2** | SDC as **sourced rule data**: the income kinds a company may owe SDC on, with rate, base and due dates. Each is entered only from a readable source. Items the owner's companies do not have are left out. The **deemed dividend distribution** for profits of tax years up to 2025 needs professional reading of the transitional law (doc 00), so it is a judgment hook: it is reported, not computed, unless a sourced rule exists. SDC items join the tax calendar (M9-6). |
| IR4 preparation data (M10-6) — **D3** | The computation exported (PDF and Excel, English and Greek) in the **order of the IR4 form**, with each line's box number **only from the official form** once it is readable. Until then the lines are labelled by their meaning, not by box. Never submitted. The XML/portal format is out of scope, as for VAT (#220). |
| Statutory financial statements (M10-7) — **D4** | A **statutory set** per entity and financial year: statement of financial position, profit or loss and other comprehensive income, **changes in equity (new)**, cash flows, all with comparatives, and **notes scaffolding**. Generated notes cover accounting policies (template text the preparer edits), property, plant and equipment (roll-forward from the register), receivables and payables, tax (the reconciliation from the final computation), share capital and reserves. Placeholders cover related parties, events after the reporting period and going concern, each needing the preparer's text. The set is frozen as a snapshot (as report packs). Lifecycle **Draft → Approved by the directors** (date, approver) → superseded by a new version. "Not audited" stays on every page. PDF and Word, English and Greek. The **framework** (headings, required statements, small-company options) is set by D4. |
| Taxonomy | The existing `IFRS_SME_CY@1.0` taxonomy gains the statutory lines the statements need, in a new version (`@1.1`), so management statements and packs keep their history. |
| iXBRL — **D6** | **Out of M10** unless a filing requirement for the owner's companies is sourced. |
| Official VAT examples (#316) | Carried forward; done as soon as the VAT guide PDF is available (D1). It does not block the other items. |
| Personal workspaces | Out of scope. |

## 4. Order and approach
One issue per item in milestone M10 under epic #85, created once this brief is approved, worked in
this order. Each item depends on the ones before it, except M10-5 and #316, which depend only on
their sources.

| # | Item | Size | Approach |
|---|---|---|---|
| 1 | M10-1 Corporate tax rule data completed | S | Adjustment categories and their treatment as sourced data in the CIT rule sets (new versions; the registry refuses a changed definition under an old id); test cases for each category; gaps named. Depends on D1. |
| 2 | M10-2 Tax computation of an actual year | L | `tax` module: computation with adjustments (mapped, capital allowances, manual with evidence and approval), losses register by year, judgment hooks, Draft → Reviewed → Final with segregation of duties, immutable by trigger, amendments; pins rule hashes; revised flags; golden computations worked by hand for 2025 (12.5%) and 2026 (15%), including a loss year and a loss used; tie-out test with the projection tax book. |
| 3 | M10-3 Provisional tax | S | Declared estimate and revisions; instalments from the rule set; the calendar takes the declared amounts. |
| 4 | M10-4 Tax entries and payment matching | M | Draft journals for current and deferred tax at final; automatic matching of posted payments to calendar items; audit. |
| 5 | M10-5 `CY.SDC` | M | Sourced SDC rule data (D2), computation per income kind, calendar items, deemed distribution as a judgment hook. Depends on D1 and D2. |
| 6 | M10-6 IR4 preparation data | M | Computation export in the return's order, with box numbers from the official form only (D3); PDF and Excel; DRAFT until final; never submitted. |
| 7 | M10-7 Statutory financial statements | L | Taxonomy `@1.1`; statement of changes in equity; notes scaffolding; frozen snapshot; directors' approval; versions; PDF and Word in English and Greek. Framework per D4. |
| 8 | M10-8 Screens, live checks and the M10 report | M | Tax computation, provisional tax, SDC and statements screens in English and Greek; live checks at desktop and phone width; the Milestone 10 report with every gap for the owner. |
| — | #316 CY VAT official worked examples | M | Carried from M9; done when the VAT guide is readable. |

Every item follows the established patterns: FORCE row-level security and composite keys for
tenant data; global rule data read-only for the runtime role; a permission on every route
(existing `tax.*` permissions plus `tax.cit.prepare`, `tax.cit.sign_off` and
`reports.statutory.approve`, proposed); an audit event for each change; problem+json errors and
Decimal money; OpenAPI regenerated; import contracts; English and Greek; one PR per issue;
PROGRESS updated; no deployment and no migration on any deployed environment.

## 5. Acceptance criteria
- **AC-T1** For a synthetic company, the 2025 computation taxes at 12.5% and the 2026 computation
  at 15% (the rule sets of their years), each equal to a computation worked by hand to the cent,
  including a loss year, a loss used and a loss expiring.
- **AC-T2** Every adjustment shows its source: an account mapping, the asset register, or a manual
  adjustment with reason, evidence and approver. An item the rules cannot decide stays open until
  a judgment covers it; the computation cannot be finalised while one is open.
- **AC-T3** A final computation cannot change (database test as the runtime role); a correction is
  a new version; a rule revised later flags it (M9-5) and its figures stay byte-identical.
- **AC-T4** On the same figures, the computation and the projection tax book give the same current
  tax for the year.
- **AC-T5** The draft tax journals balance and equal the computation; a posted payment against the
  corporate tax payable with the year's reference marks the matching calendar item paid.
- **AC-S1** Every SDC value in use has a source with a locator, or is listed as a gap; the deemed
  distribution is never computed without a sourced rule or an approved judgment.
- **AC-I1** The IR4 export equals the final computation line by line; a box number appears only
  where the official form was read.
- **AC-F1** The statutory statements tie: the balance sheet balances, the statement of changes in
  equity reconciles opening to closing equity with the result for the year, cash flow reconciles to
  cash, comparatives equal the prior year's approved set, and every note's totals equal the
  statement line they explain.
- **AC-F2** An approved set never changes; a new version supersedes it; "Not audited" appears on
  every page of every export.
- **AC-UI5** Every new screen passes axe, has no horizontal scroll at phone width, and works in
  English and Greek; exports in both languages.
- **Quality gates:** domain coverage ≥ 90%, calculation code 100% branch, all CI gates green.

## 6. Risks
- **Primary sources not readable from the development environment.** This is the main risk: M9
  could not read gov.cy, and M10 depends on more of it (law text, the IR4 form, SDC guidance). D1
  makes the owner the route for documents. Without them, M10-1, M10-5 and M10-6 ship with their gaps
  named and little data.
- **No professional verifier** (D2 of M9). Computations and statements are prepared for the owner
  and their accountant; nothing claims compliance. A verifier for the CIT and SDC rules is
  recommended before real filings rely on them.
- **Transitional rules of the 2026 reform** (losses from before 2026, deemed distribution of
  pre-2026 profits) need a professional reading; they are judgment hooks, not code.
- **Statutory framework** (D4): the wrong framework would mean the wrong statements. It is
  confirmed before M10-7 starts.

## 7. Questions for the owner
| # | Question | Proposed answer |
|---|---|---|
| D1 | How do the primary sources reach the project (Income Tax Law and its 2025 amendments, SDC Law, the IR4 form and its guide, the VAT guide for #316)? | You add PDFs of the public documents to `docs/sources/`. Each is recorded in the source library with its SHA-256 and read as data. |
| D2 | Which SDC items do your companies have (for example interest, rent, dividends paid to individuals)? | Only those you name are built; the rest are listed as out of scope. |
| D3 | Is the IR4 layout needed in M10, given the form must be read first? | Yes, as an export in the form's order; box numbers only once the form is read. |
| D4 | Which financial reporting framework do your companies' statutory statements follow, and do they use small-company options? | Your accountant confirms it before M10-7 starts. Until then, the statements use the existing IFRS-based taxonomy and are titled as prepared for the directors, not audited. |
| D5 | Who approves computations and statements? | Computations: `tax.cit.sign_off` (owners and accountants by default), never the preparer, except self-approved and labelled in a one-person workspace. Statements: `reports.statutory.approve` (owners by default), recording the directors' approval date. |
| D6 | Is iXBRL tagging needed? | No, not in M10, unless a filing requirement for your companies is sourced. |
