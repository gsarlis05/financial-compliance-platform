"""Flags: "rules revised since this was prepared" for pay runs (M9-5, #318; ADR-0090).

A posted pay run keeps the payroll rule set it was prepared with (its id and hash are pinned in
``rules``). It is flagged when a payroll rule version recorded in the registry after the run was
prepared, other than the one it used, covers the run's month. Its figures never change; nothing is
recomputed.
"""

import calendar
from uuid import UUID

from fcp.modules.rules.api import NewRuleVersion as NewVersion
from fcp.modules.rules.api import RevisionFlag, versions_since
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .models import PayRun
from .runs import RunView, run_views


def for_run(view: RunView) -> list[RevisionFlag]:
    r = view.run
    if not view.live or view.entry_status != "POSTED":
        return []
    pinned = str(r.rules.get("id", ""))
    jurisdiction = pinned.split(":", 1)[0]
    end = r.month.replace(day=calendar.monthrange(r.month.year, r.month.month)[1])
    label = f"Pay run {r.month.strftime('%m/%Y')}"

    def what(v: NewVersion) -> str:
        start = f" from {v.effective_from.strftime('%d/%m/%Y')}" if v.effective_from else ""
        return f"Payroll rules {v.version}{start} (the run used {pinned})"

    return [
        RevisionFlag(subject="PAY_RUN", subject_id=r.id, label=label, period_start=r.month,
                     period_end=end, prepared_at=r.created_at, change="NEW_VERSION", what=what(v),
                     effective_from=v.effective_from, source=v.source or "No source recorded",
                     changed_at=v.registered_at)
        for v in versions_since("PAYROLL", jurisdiction, r.created_at)
        if v.version != pinned and v.overlaps(r.month, end)
    ]  # fmt: skip


def check(ctx: WorkspaceContext, entity_id: UUID) -> list[RevisionFlag]:
    """The flags of the entity's posted pay runs (registered with the rules module)."""
    if not ctx.can("payroll.read", entity_id):
        return []
    entity = get_entity(ctx, entity_id, "payroll.read")
    found = list(PayRun.objects.filter(legal_entity_id=entity.id, cancelled_at__isnull=True)
                 .prefetch_related("lines__employee"))  # fmt: skip
    return [f for v in run_views(found) for f in for_run(v)]
