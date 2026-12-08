# ADR-0090: "Rules revised since this was prepared"
Status: **Accepted** (#318; brief 28, M9-5) · Date: 2026-12-08

## Context
Earlier figures never change: a finalised or filed VAT return keeps its snapshot, and a posted
pay run keeps the payroll rules it pinned (ADR-0056, ADR-0087). Rule corrections apply only from
their start (ADR-0072), and new rule versions enter through the registry (ADR-0087). Neither tells
the person that a finished computation now sits under different rules. AC-R6 asks that a
correction covering a finalised return's period flags it within the same request, and that the
return's figures stay byte-identical.

## Decision
- **Derived, not stored.** A flag is worked out when the computation is read. It comes from
  records that never change, each with the time it was recorded:
  - the entity's rule corrections (`taxrules_correction.created_at`);
  - the registry's versions (`rules_version.registered_at`).

  A flag therefore appears in the same request as the correction that causes it. It cannot be
  lost, duplicated or left stale, and nothing is written to a finished computation. Storing flags
  would also need a write in every tenant when a global version is registered during `migrate`,
  under row-level security; deriving them avoids that.
- **Who decides what covers what.** The module that owns a computation registers a check with the
  `rules` module (`register_revision_check`), as for rules and case runners. `rules` imports
  neither `tax` nor `payroll`.
  - **VAT returns** (finalised or filed; drafts are regenerated instead). A return is flagged for
    each of these, recorded after the return was generated:
    - a box rule correction from a date on or before the period's start, since box corrections
      apply to returns starting on or after their date;
    - a VAT code correction of the rate, treatment or category, from a date on or before the
      period's end, for a code the return used (a name change moves no figure);
    - a box rules version covering the period, other than the one pinned;
    - a VAT code version covering the period, for a code the return used, whose rate or treatment
      differs from the one used.
  - **Pay runs** (posted, live): a payroll rule version recorded after the run was prepared,
    other than the one pinned, that covers the run's month.

  The id comparisons keep the first registry sync (M9-1), which recorded every existing version
  after older computations, from flagging them.
- **Shown.** The VAT report and the pay run carry `revised_since`. Each flag holds the change, its
  start, when it was recorded and its source, or "No source recorded" when the registry has none.
  The screens show **Rules revised since this was prepared**. `GET …/rules/revisions` lists every
  flagged computation of the entity, and the Rules and sources screen shows that list. Pay runs
  are included only for people with `payroll.read`.

## Consequences
- Nothing is recomputed and no figure moves. The person decides on an amendment (VAT already
  supports new versions) or a correction.
- A flag cannot be dismissed. It stays as long as the change and the computation exist, which
  matches the record: the computation was prepared under the earlier rules.
- Corporate tax has no finished computation record yet, so corporate tax corrections flag
  nothing. They will once one exists.
