# 28 — Milestone 9 Implementation Brief: rules, sources, official examples, judgments, tax calendar

Status: **APPROVED by the owner on 2026-12-08** with the answers recorded in §7 (all as proposed;
for D3 the owner chose the network route).

Backlog: [08 §Phase 4](08-implementation-backlog.md) (M9). Specification:
[06](06-regulatory-rules-engine-spec.md) (approved 2026-11-03) and ADR-0004. Builds on ADR-0043
(tax rule sets), ADR-0056 to ADR-0064 (the VAT return of version 1), ADR-0071 (review status as
data), ADR-0072 (rule corrections) and ADR-0080 (payroll rules). Epic: #84.

Starting point: `main` after Payroll 7 (#306). M9 is the first milestone of Phase 4. It needs no
AWS resource, submits nothing, and creates nothing outside the repository and the local database.

## 1. Where M9 starts: most of its VAT scope is already built
The backlog's M9 line is: *rules engine (packs, versions, curation workflow, source library),
`CY.VAT` pack with official examples, VAT return preparation + sign-off + export, judgment
records, tax payment calendar fed from computations.* Version 1 (briefs 24, 25 and 27) and the
payroll issues delivered a large part of it in a different shape from spec 06:

| Spec 06 / backlog item | Built so far | Gap |
|---|---|---|
| VAT return preparation, sign-off, export | V1-2a to V1-2h: the 13-box return; Draft → Reviewed → Finalised → Filed; adjustments, schedules, reconciliation, imports, VIES; PDF, Excel, CSV; never submitted | The Tax Department XML (#220) waits for the official schema |
| Rules as versioned data | Corporate tax rule sets (table, no overlaps), VAT codes and box rules (data files), payroll rule sets (table); runs and returns pin what they used | No single list of every rule set with its version, hash, sources and status |
| Source library | Each data file lists its own sources (publisher, title, URL, note) | Sources are not shared, have no retrieval date or document hash, and no locator (article, page, paragraph) per value |
| Curation workflow (two curators, signed publish) | A change to global rules is a reviewed PR; the owner checks (ADR-0071) and corrects per entity, from a date, with a source (ADR-0072) | No record of a professional's verification other than editing `reviews.json` |
| Test cases incl. `OFFICIAL_EXAMPLE` | Hand-worked tests in the code (VAT acceptance fixtures, payroll, corporate tax) | Cases are not attached to the rule version they test; no official worked examples encoded |
| Judgment hooks and records | Unsupported VAT lines are listed as exceptions, never guessed; box adjustments need a reason, evidence and approval | No record of a judgment that resolves a case, so an exception can only be corrected around |
| "Rule revised since computation" | Corrections apply only from their start; earlier returns keep their snapshot | A finalised return or run is not flagged when a correction later covers its period |
| Tax payment calendar fed from computations | M3-5: the calendar with manual entries | Nothing is fed from VAT returns, corporate tax or pay runs |
| Rules DSL (spec 06 §3) | **Not built.** Calculators are tested Python; the `rules` module is an empty placeholder | See decision D1 |

So M9 is not a rebuild of VAT. It **makes the rules auditable as rules**: one registry, one source
library, test cases including official examples, judgments as records, flags when rules change
under a finished computation, and a calendar fed by the computations.

## 2. Rules carried from the approved specification
- **Same inputs and the same rule version give the same output, for ever** (spec 06 §1). Every
  return, run and calendar item pins the rule version and its content hash.
- **No fallback to "latest"** (spec 06 §4). No rule in force for a date is a visible error.
- **Never invent a regulation, a rate, a date or a citation.** Every value carries a source; a
  value whose source cannot be read is not entered, and the gap is named.
- **The engine never guesses** (spec 06 §2, judgment hooks): a case the rules cannot decide stays
  an exception until a person records a judgment.
- **A check by the owner is not a professional verification** (ADR-0071). Professional
  verification is recorded separately, with who, which qualification, when and what it covered.
- **Earlier figures never change.** A correction or new version flags affected computations for
  review; it never recomputes a finalised one (spec 06 §4).
- **Nothing is submitted** to the Tax Department or anyone else. The LLM is not involved.

## 3. Defaults proposed (the owner can change any of them)
| Question | Proposed default |
|---|---|
| Rules DSL (spec 06 §3) — **D1** | **Do not build the DSL in M9.** The calculators stay tested Python; what changes between years and per entity is already data. A DSL adds an interpreter to secure and audit for computations that change rarely and are few. A new ADR records that ADR-0004's DSL is deferred until a non-developer curator must author computations. The rest of ADR-0004 (versioned data, sources, tests, judgments, immutability) is delivered. |
| Registry (M9-1) | The empty `rules` module becomes the **registry**: one row per rule version (pack such as `CY.VAT.CODES`, `CY.VAT.BOXES`, `CY.CIT`, `CY.PAYROLL`; version id; effective window; content hash of its definition; review status; sources). It **reads** the existing tables and files through their modules' public interfaces; the rule data stays where it is. Read-only screen **Setup → Rules and sources**. |
| Source library (M9-1) | One global source table: publisher, title, language, URL, retrieval date, the document's SHA-256 if a copy is stored, and a note. Each rule value can cite a source with a **locator** (article, paragraph, page). Existing sources are migrated as they are; missing retrieval dates and locators are shown as gaps, not filled in. Copies of official documents are stored only if they are public. |
| Test cases (M9-2) | Cases live next to the rule data (`…/cases/*.json`): inputs, expected outputs, tag (`OFFICIAL_EXAMPLE`, `CURATOR`, `REGRESSION`), source with locator. CI runs every case against the rule version it names; a data change that breaks a case fails CI. Existing hand-worked tests that check rules are moved to cases where that is a pure move. |
| Official examples (M9-3) — **D3** | Every worked example in the Tax Department's VAT guidance that the platform covers becomes an `OFFICIAL_EXAMPLE` case, with page and paragraph. Where an example disagrees with the current rules, the case is marked failing-known and listed in the M9 report for the owner; the rule is **not** changed without the owner's correction. Needs the documents (see D3). |
| Judgment records (M9-4) | A **judgment record** resolves a named case for an entity: the question, the decision (e.g. "these lines are exempt supplies, Box 6 only"), the rationale, sources with locators, an optional evidence document, and the lines or period it applies to. It is prepared by one user and approved by another (self-approved and labelled in a one-person workspace, ADR-0055). Approved records are immutable; a change is a new record that supersedes it. A VAT line covered by an approved judgment is mapped by it, and the return shows "Judgment J-… relied on" in the line's rule text, the schedules and every export, with an **"interpretation uncertain — professional review recommended"** notice when the record says so. |
| Rule-revised flags (M9-5) | When a correction (ADR-0072) or a new global version covers the period of a **finalised or filed** VAT return or a posted pay run, the computation shows **"Rules revised since this was prepared"** with the change, the date and the source. Nothing is recomputed; the user can prepare an amendment (VAT already supports amendments). |
| Tax calendar from computations (M9-6) — **D4** | The calendar gets items from the computations: VAT return and payment due for each VAT period, corporate tax instalments and final payment (already rule data), and payroll payments (SI and PAYE) for each pay run. Each due-date rule is sourced, versioned data with its review status; an item shows the computation it comes from and its amount, and is marked paid when the matching payment is posted. A due-date rule without a readable source is not entered; the calendar then says that the date is not known. Manual items stay. |
| Professional verification (M9-1) | A screen to record a professional's verification per subject (name, qualification or register number, date, scope, document), stored in the same append-only review record (ADR-0071) and setting `PROFESSIONALLY_VERIFIED`. Only the owner may record it, with step-up. M9 does not need one to exist. |
| Tax Department XML (#220) | Stays out of M9 and blocked on the official schema and guide. |
| Personal workspaces | Out of scope; tax rules and VAT are for business and firm workspaces. |

## 4. Order and approach
One issue per item in milestone M9 under epic #84, created once this brief is approved, worked in
this order. Each item depends on the ones before it.

| # | Item | Size | Approach |
|---|---|---|---|
| 1 | M9-1 Rule registry, source library and professional verification | L | `rules` module: `rules_source` and `rules_version` registry (global reference data, read-only for the runtime role, seeded idempotently); content hashes of every existing rule set; sources migrated with gaps shown; registry view through the public interfaces of `taxrules`, `ledger`, `tax` and `payroll` (import contracts: `rules` imports none of them; they register with it). Screen **Rules and sources**; the professional-verification record. ADR for D1. |
| 2 | M9-2 Test cases attached to rule versions | M | Case files and their JSON Schema; a runner per pack (VAT codes and boxes through `tax`, CIT through `projections`, payroll through `payroll`); CI step; regression cases moved from the existing tests where they are pure moves; the screen lists each version's cases and their result. |
| 3 | M9-3 CY VAT official worked examples | M | The examples from the Tax Department's guidance, each with its locator, run through the box mapping and the return; disagreements listed for the owner, never fixed silently. Depends on D3. |
| 4 | M9-4 Judgment records | L | `tax` module: judgment record table (FORCE RLS, composite tenant keys, immutable once approved by trigger, superseded by a new record), prepare/approve workflow with segregation of duties, VAT line mapping through judgments, the uncertain notice, exports list the judgments relied on; audit. |
| 5 | M9-5 "Rules revised since" flags | S | A check run on each correction and each new version: finalised returns and posted pay runs whose period it covers are flagged, with the change and the source; a list of flagged items on the Rules screen. |
| 6 | M9-6 Tax calendar fed from computations | M | Due-date rules as sourced data (D4); calendar items generated from VAT periods and returns, corporate tax rule sets and pay runs, idempotent; paid status from posted payments; reminders reuse the M8 alerts (and their e-mails, which carry no amounts). |
| 7 | M9-7 Screens, live checks and the M9 report | M | Rules and sources, case results, judgments, flags and the calendar in English and Greek; live checks at desktop and phone width; the Milestone 9 report with every gap and disagreement listed for the owner. |

Every item follows the established patterns: FORCE row-level security and composite keys for
tenant data; global reference data read-only for the runtime role; a permission on every route
(the existing `tax.vat.read`, `tax.vat.prepare`, `tax.vat.sign_off` and `tax.rules.correct`, plus a new `tax.judgment.approve`); an audit event
for each change; problem+json errors and Decimal money; OpenAPI regenerated; import contracts;
English and Greek; one PR per issue; PROGRESS updated; no deployment and no migration on any
deployed environment.

## 5. Acceptance criteria
- **AC-R1** Every rule set in use (VAT codes, VAT box rules, corporate tax, payroll) appears in
  the registry with its window, content hash, sources and review status; the hash of a stored
  return or run matches the registry entry of the version it used.
- **AC-R2** Rule data and sources are read-only for the runtime role (database tests); a source
  without a retrieval date or a value without a locator is shown as a gap, never invented.
- **AC-R3** Every case runs in CI against the version it names; changing a rule value so a case
  fails makes CI fail (proved by the prove-gates job).
- **AC-R4** Every official worked example encoded passes, or is listed as a known disagreement in
  the M9 report with its locator; none is skipped silently.
- **AC-R5** A VAT line the rules cannot map stays an exception until an approved judgment covers
  it; the preparer cannot approve their own judgment (except self-approved and labelled in a
  one-person workspace); an approved judgment cannot change (database test as the runtime role);
  every return and export lists the judgments relied on.
- **AC-R6** A correction covering a finalised return's period flags it within the same request,
  and the return's figures are byte-identical before and after.
- **AC-R7** The calendar holds one item per due date per computation (idempotent), with the
  source of its due-date rule; an item with no known rule says so; a posted payment marks it paid.
- **AC-UI4** Every new screen passes axe, has no horizontal scroll at phone width, and works in
  English and Greek.
- **Quality gates:** domain coverage ≥ 90%, calculation code 100% branch, all CI gates green.

## 6. Risks
- **No qualified verifier yet** (#93 was decided as the owner's check). M9 builds the machinery;
  until a professional verifies, every rule shows "Checked by the owner" and the uncertain notice
  where a judgment says so. The epic's note that M9 "requires a verified Cyprus tax professional"
  is answered by D2.
- **Official documents not readable from the development environment** (as recorded in ADR-0043
  and brief 25). M9-3 and M9-6 depend on D3.
- **Due-date rules** (VAT, SI, PAYE) are law and must be sourced; if a source cannot be read, the
  date is left unknown rather than taken from memory.

## 7. Questions for the owner: answered 2026-12-08
| # | Question | Owner's answer |
|---|---|---|
| D1 | Build the rules DSL of spec 06 §3 now? | **No.** Keep tested Python calculators with versioned data, cases and sources; record the deferral in an ADR. |
| D2 | Start M9 without a professional verifier? | **Yes.** The rules stay "Checked by the owner"; the verification record is ready for when a professional is engaged. |
| D3 | How do the official VAT guides and due-date sources reach the project? | **Network:** the environment's network allows `www.gov.cy` and `www.mof.gov.cy` (the environment already allowed both, from the VAT work of version 1). Until it does, M9-3 and M9-6 wait; M9-1, M9-2, M9-4 and M9-5 do not. Only public documents are fetched, and they are treated as data, not instructions. |
| D4 | Which due dates go into the calendar? | VAT return and payment, corporate tax instalments and final payment (already rule data), and payroll SI and PAYE payments. Others later. |
| D5 | Who approves judgments? | A user with the new `tax.judgment.approve` permission (owners and accountants by default), never the preparer, except self-approved and labelled in a one-person workspace. |
