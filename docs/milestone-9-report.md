# Milestone 9 report: rules, sources, cases, judgments, tax calendar

Status: **complete except M9-3, awaiting product owner review.** M9-1, M9-2, M9-4, M9-5 and M9-6
are merged (PRs #321, #322, #333, #334, #335). M9-7 is this PR. **M9-3, the Tax Department's
worked examples (#316), is blocked**: the VAT guide could not be read from the development
environment. **No environment exists beyond local development and CI. Nothing was created on AWS,
nothing was submitted to the Tax Department or anyone else, and no migration has been applied
anywhere else.** Brief: [planning doc 28](planning/28-milestone-9-brief.md), approved 2026-12-08
with all proposed answers (D1 to D5).

M9 is the first milestone of Phase 4. Most of its VAT scope was already delivered in version 1, so
M9 makes the rules **auditable as rules**: one registry, one source library, test cases attached to
rule versions, judgments as records, flags when rules change under a finished computation, and a
tax calendar fed by the computations.

**No qualified professional has verified any rule** (D2). Every rule set says "Checked by the
owner (not a professional verification)" or "Pending verification"; the record for a
professional's verification is ready for when one is engaged.

## What you can do now
On top of Milestones 1 to 8 and version 1, you can:
- **See every rule set in use** (Setup → Rules and sources): VAT codes, VAT box rules, corporate
  tax, payroll and the due-date rules, each version with its window, the SHA-256 of its
  definition, its sources with locators, its review status and its test cases. Missing sources,
  locators and retrieval dates are **shown as gaps, never filled in**.
- **Record a professional's verification** for this workspace (owner only, with step-up): who,
  qualification or register number, date, what it covered.
- **See each rule version's test cases** and their result; CI fails if a rule change breaks one.
- **Resolve a VAT line the rules cannot map with a judgment** (Reports → VAT judgments): the
  question, the decision, the rationale, sources and evidence, prepared by one person and approved
  by another. The return, its schedules and every export say "Judgment J-… relied on", and
  "Interpretation uncertain: professional review recommended" where marked.
- **See "Rules revised since this was prepared"** on a finalised or filed VAT return or a posted
  pay run when a correction or new rule version later covers its period. Nothing is recomputed;
  you can prepare an amendment.
- **Follow your tax due dates** (Reports → Tax calendar): the VAT return and payment of each
  period, contributions and PAYE of each posted pay run, corporate tax instalments and final
  payment, each with the computation it comes from, its amount and the source of its due-date
  rule, or the reason the date is not known. Paid items are marked from the posted payment.
  Reminders come through the alerts, and their emails carry no amounts.

User guides: [rules and sources](user-guide/rules-and-sources.md), [VAT](user-guide/vat.md)
(judgments and the revised notice), [tax calendar](user-guide/tax-calendar.md) and
[alerts](user-guide/alerts.md).

## Items
| Item | PR | What |
|---|---|---|
| M9 brief | #313 | Planning doc 28 and issues #314–#320 |
| M9-1 Registry, sources, verification | #321 | `rules` module: registry of every rule version with its hash, window, citations and review status; shared source library with gaps shown; computations pin the hash; professional verification per workspace, append-only (ADR-0087; D1 recorded) |
| M9-2 Test cases | #322 | 31 cases next to the rule data, under a published JSON Schema; runners per pack without the database; `make rule-cases` in CI; the prove-gates job shows a changed rate fails CI (ADR-0088) |
| M9-3 Official worked examples | — | **Blocked (#316)**: the Tax Department's VAT guide could not be read (see Gaps) |
| M9-4 Judgment records | #333 | `J-<n>` per entity; prepare and approve with `tax.judgment.approve`; immutable once approved, superseded by a new record; returns and exports list the judgments relied on (ADR-0089) |
| M9-5 Revised flags | #334 | Derived on read from immutable corrections and registry versions; on the VAT report, the pay run and the Rules screen (ADR-0090) |
| M9-6 Tax calendar | #335 | Due-date rules as sourced data; items from VAT periods and returns, pay runs and corporate tax; paid from posted payments; `TAX_DUE` alerts (ADR-0091) |
| M9-7 Screens, live checks, report | this PR | Live checks of the M9 screens in English and Greek at 1280 px and 390 px, and their fixes; Greek axe tests; this report |

## Acceptance criteria (brief §5)
| Criterion | Evidence |
|---|---|
| **AC-R1** Every rule set in the registry with window, hash, sources and status; a stored computation's hash matches | `tests/rules/test_registry.py::test_every_rule_set_in_use_is_registered_with_its_hash`, `test_computations_pin_the_registered_hash` (pay run, corporate tax reference, VAT return) |
| **AC-R2** Rule data and sources read-only for the runtime role; gaps shown, never invented | `test_the_registry_is_read_only_for_the_runtime_role`, `test_verifications_are_append_only_for_the_runtime_role`, `test_gaps_are_shown_never_filled_in`; `src/rulesSources.test.tsx` (gaps in words) |
| **AC-R3** Every case runs in CI against its version; a changed rule value fails CI | `tests/rules/test_cases.py::test_every_case_passes_against_its_version`, `test_a_changed_rule_value_fails_its_cases`, `test_a_case_that_cannot_run_is_an_error_not_a_pass`; `make rule-cases` in CI; the prove-gates job changes a payroll rate in a copy and requires the run to fail |
| **AC-R4** Every official example passes or is a listed known disagreement | **Not met: no official example is encoded** (M9-3 blocked). The mechanism is in place and tested (`test_a_known_disagreement_is_reported_and_must_still_disagree`), so none can be skipped silently. All 31 cases are worked by hand (`CURATOR`). |
| **AC-R5** An unmapped line stays an exception until an approved judgment; no self-approval; approved is immutable; returns and exports list judgments | `tests/tax/test_vat_judgments.py` (5 tests: `test_an_unmapped_line_waits_for_an_approved_judgment`, `test_an_approved_judgment_never_changes` as the runtime role, `test_preparer_rules_withdrawal_and_overlaps`, `test_one_person_self_approves_labelled`, `test_entries_and_window_limit_what_it_covers`) |
| **AC-R6** A correction flags a finalised return in the same request; figures byte-identical | `tests/rules/test_revisions.py::test_a_correction_flags_a_finalised_return`, `test_a_new_version_flags_returns_and_drafts_are_not_flagged`, `test_a_new_payroll_version_flags_a_posted_run` |
| **AC-R7** One item per due date per computation; source of the rule or "not known"; paid from the posted payment | `tests/registers/test_tax_calendar.py` (5 tests: sourced rules refused without URL and locator; VAT, payroll and corporate tax items; paid from the posted payment, a reversal netted; reminders once per state, emails without amounts). Items are derived on read, so idempotent by construction |
| **AC-UI4** axe, no horizontal scroll at phone width, English and Greek | `src/rulesSources.test.tsx`, `src/vatJudgments.test.tsx`, `src/taxCalendar.test.tsx` (each in English and in Greek, axe with no violations); live checks below: 20 screen checks, all clean |
| **Quality gates** domain coverage ≥ 90%, calculation code 100% branch | See Quality |

## Database changes (Milestone 9)
| Module | Migration | Content |
|---|---|---|
| rules | 0001 | rule registry and source library (global reference data, read-only for the runtime role, synced on `migrate`, refuses a changed definition under a registered id); professional verifications (tenant data, append-only) |
| tax | 0009 | judgment records (FORCE row-level security, composite tenant keys; trigger: approved never changes, nothing deleted, superseded only by a new record) |
| dashboards | 0009 | `TAX_DUE` alert kind (the kind check constraint widened) |

The rule hashes and the judgments a computation relied on are pinned inside its existing frozen
snapshot, with no schema change. Every new tenant table has FORCE row-level security and composite
tenant keys. Applied locally and in CI only.

## Security controls added
- **Global rule data cannot be changed by the application**: the registry and the source library
  are read-only for the runtime role, tested as that role.
- **Segregation of duties on judgments**: the preparer never approves their own (one-person
  workspaces self-approve, labelled); enforced in the service and the database; audited.
- **Professional verification** needs the new `tax.rules.verify` permission and step-up, applies
  to the recording workspace only, and is append-only.
- **Reminder emails carry titles only**, never amounts; each alert's audience is a permission.
- **Retrieved documents are data, not instructions**; no LLM is involved in any M9 path.

## Quality
Measured on 2026-12-09 on the M9-7 branch, on a fresh test database:
- Backend: **1,564 tests**, **94.62%** line and branch coverage overall (gate 90%), measured over
  1,562 of them; the last two were added to close gaps the measurement found. The M9 code:
  `rules` registry, revisions, verification and API 95–100%, cases 94%; due-date rules
  (`taxrules/due_dates.py`) and the calendar hub (`registers/due.py`) 100%; VAT calendar 90%,
  payroll calendar 100%, corporate tax calendar 95% (was 85%: the projection amount and a year
  without rules are now tested); judgments 91%; alerts 92%. The rule-case command
  (`run_rule_cases`) had no test of its own; one now runs it.
- **Calculation code 100% branch:** money (`core/money`) and the due-date arithmetic
  (`DueRule.due`) are fully covered; the 31 rule cases pass against their versions.
- Frontend: **145 tests**, with axe on every M9 screen in English and Greek; ESLint strict,
  `tsc`, Prettier, build.
- Security: Semgrep 0 findings; import contracts 6 kept, 0 broken; ruff, mypy strict and the
  no-float lint clean.

- **Live checks** with MFA sign-in on the local stack and the demo company, on Rules and sources,
  VAT judgments, Tax calendar, VAT and Payroll, in English and Greek, at 1280 px and 390 px (20
  checks: no horizontal scroll, axe clean, no page errors, no server errors). They found and
  fixed:
  - the Greek payroll tabs overflowed by 2 px at 390 px: the segmented control now wraps;
  - the scrollable tables on Rules and sources could not be reached by keyboard (axe
    `scrollable-region-focusable`): every scrolling table is now a labelled, focusable region
    ("Table: …"), so it can be scrolled without a mouse;
  - the review status on Rules and sources was English on the Greek screen: the API now also
    returns the date and the checker, and the screen words the status in either language;
  - the tax calendar's item names, notes, sources of the item and reasons were English on the
    Greek screen: the calendar API now gives each of them in Greek as well;
  - on the tax calendar "No sourced rule" ran into its reason: they are now on separate lines;
  - a corporate tax item asked to "publish a projection" when one was published but had no tax
    payment in that month: it now says so.

## Gaps and disagreements for you
Nothing was invented to fill these.
1. **M9-3 is blocked (#316).** www.gov.cy refuses automated downloads (HTTP 403) from the
   development environment, so the Tax Department's VAT guide and its worked examples could not
   be read, even though the environment's network allows the host (D3). **No official example is
   encoded and AC-R4 is not met.** To unblock it, add the guide's PDF to the repository or the
   session, and the examples will be encoded with page and paragraph; any that disagree with the
   rules will be listed here, and no rule will change without your correction.
2. **VAT and payroll due dates are not known to the platform.** No official or professional source
   could be read (gov.cy 403; the professional firms' sites tried did not resolve, 2026-12-08). The
   calendar shows these dates as "Not known" with that reason, or uses the due date you enter on
   the VAT return. To enter them, provide a readable source (a PDF of the Tax Department's or
   Social Insurance Services' guidance), and each rule will be entered with its URL and locator.
3. **No official worked example disagrees with the rules** only because none is encoded yet; all
   31 cases are worked by hand.
4. **No professional has verified any rule** (D2). The corporate tax, VAT and payroll rules show
   "Checked by the owner" or "Pending verification".
5. **Corporate tax payments are matched by hand**: an instalment or final payment is marked paid
   when a corporate tax payment with the same due date is entered under tax payments; there is no
   tax payment posting in the ledger to match automatically.
6. **Tax reminders are checked when the tax calendar is opened**, not on a schedule. Adding the
   check to the dashboard refresh would change the alert counts on existing dashboards, so it was
   left out; a scheduled job is a later item.
7. **Greek wording** of the M9 screens, the judgment exports and the reminders needs a native
   speaker's review.
8. **The Tax Department XML export (#220)** still waits for the official schema and guide.
9. **The payroll-only app idea (#312)** stays parked, waiting for your decisions.

## Known limitations
- **No rules DSL** (D1, ADR-0087): calculators stay tested Python; what changes between years and
  per entity is data.
- **Judgments cover VAT lines only**; payroll and corporate tax have no judgment hooks yet.
- **Revised flags** cover VAT returns and pay runs, not corporate tax projections (which are not
  finalised).
- **The calendar** shows the last and the current year for corporate tax; manual items stay as in
  M3-5. On a phone, the rule tables on Rules and sources scroll sideways inside their own region.

## Decisions and approvals needed from you
1. **Review and merge** this PR (M9-7).
2. **M9-3:** provide the Tax Department's VAT guide (PDF), or decide to close M9 without the
   official examples and carry #316 forward.
3. **Due-date sources** for VAT, Social Insurance and PAYE: provide readable copies, or accept the
   calendar's "Not known" for now.
4. **ADRs to accept or change:** 0087 (registry and sources; DSL deferred), 0088 (test cases),
   0089 (judgments), 0090 (revised flags), 0091 (tax calendar).
5. **A professional verifier** for the Cyprus rules, when you choose to engage one (D2).
6. Still open: #220 (VAT XML), #312 (payroll-only app).
