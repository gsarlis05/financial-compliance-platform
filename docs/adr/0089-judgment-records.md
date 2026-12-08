# ADR-0089: Judgment records for VAT lines the rules cannot map
Status: **Accepted** (#317; brief 28, M9-4) · Date: 2026-12-08

## Context
The VAT box rules never guess (spec 06 §2; brief 25). A line whose category and kind they do not
map, such as an exempt purchase or the value of an import, is listed as an exception. Until M9 the
only ways around it were a manual box adjustment or a rule correction (ADR-0072). Neither records
the reasoning as a judgment on a named case. Brief 28 asks for judgment records: prepared by one
person, approved by another, immutable once approved, relied on visibly by returns and exports
(AC-R5). The owner's decision D5 gives approval to a new `tax.judgment.approve` permission
(owners and accountants by default), never the preparer, except self-approved and labelled in a
one-person workspace (ADR-0055).

## Decision
- **Record.** `tax_vat_judgment` is tenant data with FORCE row-level security and composite tenant
  keys (to the entity and to the judgment it supersedes). Each judgment has:
  - its number, `J-<n>` per entity;
  - the question, the decision and the rationale;
  - its sources, each with a title and a locator, and optional evidence;
  - an `uncertain` flag;
  - the lines it covers: a VAT category, a line kind, a date window on the accounting date, and
    optionally entry references;
  - what it decides: the boxes the lines go to, or that they are excluded.
- **Workflow.**
  - Prepared with `tax.vat.prepare`, it starts as proposed.
  - It is approved or rejected once, with `tax.judgment.approve`. The preparer may withdraw their
    own proposal, which is recorded as rejected with the note.
  - The approver is never the preparer, except self-approved in a one-person workspace.
  - Each step is audited (`tax.judgment.prepared`, `approved`, `rejected`, `withdrawn`,
    `superseded`).
- **Database guarantees** (trigger `tax_vat_judgment_guard` and the shared
  `tenancy_self_approval_guard`):
  - a judgment's content never changes, and nothing is deleted;
  - the decision is taken once, and self-approval is refused outside a one-person workspace;
  - an approved judgment changes only to *superseded*, and only once a judgment that supersedes it
    is approved;
  - a judgment supersedes only an approved judgment of the same entity.
- **Mapping.**
  - When a return is computed, the entity's approved judgments whose window overlaps the period
    are passed to the pure computation.
  - A judgment applies only to a line the rules (with the entity's corrections) report as
    unsupported. Rules and corrections keep precedence: a judgment resolves a case, it does not
    change a rule. To change a rule, correct it (ADR-0072).
  - A line covered by exactly one judgment is mapped by it. Its rule text reads
    `Judgment J-<n> relied on: <decision>`.
  - A line covered by more than one stays an exception naming them. The platform never chooses
    between judgments.
- **Pinned and listed.**
  - The return's snapshot holds `judgments` (each one relied on, as it stood) and `uncertain`.
    Both sit inside the return's figures, so they are part of its fingerprint.
  - The screen, the Excel summary and its Judgments sheet, the PDF and the CSV's rule column list
    them. Where a judgment is marked uncertain, they add "Interpretation uncertain: professional
    review recommended".
  - Reports prepared earlier keep their snapshot. A draft picks up a newly approved judgment when
    it is regenerated.

## Consequences
- An exception that only a person can decide has a durable, reviewable record, with its sources
  and its approver, and every return that relies on it says so.
- Judgments cover VAT lines only. Corporate tax and payroll have no unmapped cases today.
- Whether a judgment is right is a professional question. The record shows who decided and on
  what, and the uncertain notice asks for review. It is not a professional verification
  (ADR-0071, ADR-0087).
