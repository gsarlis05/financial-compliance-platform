# ADR-0087: Rule registry, source library and professional verification; the rules DSL deferred
Status: **Accepted** (#314; brief 28, approved by the owner 2026-12-08, answers D1 and D2) ·
Date: 2026-12-08

## Context
ADR-0004 asks for rules as versioned data with sources, test cases, immutable published versions
and a small sandboxed DSL that evaluates them. By Milestone 9 the platform has four sets of
rules, each stored by the module that uses it:

- VAT codes, in `ledger` (a table seeded from `ledger/vat/cy.json`);
- the VAT return's box rules, in `tax` (`data/cy_vat_boxes_v<n>.json`);
- corporate tax rule sets and payroll rule sets, in `taxrules` (tables seeded from JSON).

Their calculators are tested Python, and what changes between years or entities is already data,
with corrections per entity (ADR-0072). Missing were one list of every version with a fingerprint
of its content, a shared source library, and a place to record a professional's verification
other than editing `reviews.json` (ADR-0071).

## Decision
- **The DSL is deferred (D1).** The calculators stay tested Python over versioned data. A DSL
  adds an interpreter to secure and audit for computations that are few and change rarely; it is
  reconsidered when a curator who is not a developer must author computations. The rest of
  ADR-0004 stands and M9 delivers it: versioned data, sources, test cases (M9-2, M9-3),
  judgments (M9-4) and immutable versions (below).
- **The registry.** The `rules` module records one row per rule version (`rules_version`):
  - **Fields:** the pack (`<jurisdiction>.<kind>`, e.g. `CY.PAYROLL`), the owning module's id,
    the window, the definition and its SHA-256 hash (of canonical JSON with sorted keys and no
    spaces; floats are refused), its citations and its review subject.
  - **Where the data stays:** rule data is not moved. Each owning module registers a provider in
    `AppConfig.ready()` through `rules.api.register_rules`, and an import contract forbids `rules`
    from importing those modules.
  - **When it syncs:** the registry follows every `migrate` (a `post_migrate` receiver) and the
    `seed_reference_data` command, where it runs after every other seeder (`register_seeder(...,
    last=True)`).
- **What is hashed** is what decides a computation, not labels:
  - VAT codes: the code, treatment, category, rate and start.
  - Box rules: the boxes, rules, exclusions and unsupported categories.
  - Corporate tax: the rate, loss carry-forward, tax year, instalments and final payment.
  - Payroll: the start and all parameters.

  Naming a code, or closing a window when a new version starts, is not a new version.
- **Versions never change.** If a definition changes under an id that is already registered,
  the sync fails and names the version: a change must be a new version, because computations
  that pinned the id would otherwise no longer be reproducible (spec 06 §1).
- **Computations pin the hash.** Pay runs and corporate tax rule references carry `hash` in
  `as_refs`, and VAT returns carry `rules_hash` next to `rules`. `rules.api.matches` checks a
  pinned definition against the registry (AC-R1). Records made before M9 keep the id they pinned.
- **The source library** (`rules_source`) holds each document once, keyed by its URL (or
  publisher and title), whatever cites it. A citation adds the locator (article, section, page).
  Retrieval date, language and the SHA-256 of a stored public copy come from
  `rules/data/sources.json`, and only when a person actually retrieved the document. Gaps are shown,
  never filled in:
  - a version with no source;
  - a citation with no locator;
  - a source with no link, publisher or retrieval date.
- **Read-only for the runtime role.** Both registry tables are global reference data, `SELECT`
  only (AC-R2).
- **Professional verification (D2) is recorded per workspace.** Rules are shared by every
  workspace, so a professional engaged by one firm cannot vouch for them for another.
  `rules_professional_verification` is tenant data:
  - it has FORCE row-level security, is append-only for the runtime role, and a trigger refuses
    any change or deletion;
  - each record names the professional, their qualification or register number, the date, the
    scope, an optional reference and the versions verified;
  - the latest record per pack applies, and a mistake is corrected by recording a withdrawal;
  - recording one needs the new `tax.rules.verify` permission (owner and partner) and a recent
    sign-in, and is audited (`rules.verification.recorded`).

  A platform-wide verification stays a reviewed change to `reviews.json` (ADR-0071). The order of
  precedence for a version's status is:
  1. the workspace's verification;
  2. the row's own professional flag;
  3. the platform's review record.

  A check by the owner is never shown as a professional verification.
- **The screen** Setup → Rules and sources lists the versions by pack with their window, status,
  sources, gaps and hash; then the source library; then the verification record and its form.

## Consequences
+ Every rule in use is listed in one place with a fingerprint, sources and status, and a changed
  definition under an existing id cannot reach a database.
+ Later M9 items build on it: test cases attach to registered versions (M9-2), flags compare a
  computation's pinned version with the registry (M9-5), due-date rules register as a pack (M9-6).
− A workspace's verification shows on the registry screen. Payslips, VAT exports and projections
  still word their notes from the platform record. Carrying the workspace's record into them is
  part of M9-7.
− The VAT code catalogue cites no source and the other sets have no locators. These gaps are now
  visible, and are closed in M9-3 from the official documents.

## Alternatives considered
- **Build the DSL now:** see D1.
- **Move all rule data into the `rules` module:** a large migration for no gain in auditability,
  and the owning modules would lose their checks.
- **Compute the registry on every read without storing it:** this cannot detect a definition
  changed in place, and has no registration date.
- **A global verification table written by workspace owners:** one tenant would change what every
  tenant sees.
