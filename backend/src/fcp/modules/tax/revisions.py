"""Flags: "rules revised since this was prepared" for VAT returns (M9-5, #318; ADR-0090).

A finalised or filed return keeps the rules it was prepared with: its snapshot, figures and
fingerprint never change and nothing is recomputed. It is flagged when, after it was prepared:

- the entity corrected a **box rule** that applies to it (a box rule correction applies to returns
  whose period starts on or after its date);
- the entity corrected the rate, treatment or category of a **VAT code** the return used, from a
  date within or before its period (a code correction applies to lines dated from its date);
- the registry recorded a **new version of the box rules** covering its period, other than the
  one it used, or a **VAT code version** covering its period for a code it used, with another rate
  or treatment than the one it used.
"""

from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from fcp.modules.rules.api import RevisionFlag, versions_since
from fcp.modules.taxrules.api import Kind, all_for
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .models import VatReport

FINISHED = (VatReport.Status.FINALISED, VatReport.Status.FILED)
FIGURES = ("rate", "treatment", "category")  # a code's name changes no figure


def _day(value: date) -> str:
    return value.strftime("%d/%m/%Y")


def _rate(value: Any) -> Decimal | None:
    return None if value in (None, "") else Decimal(str(value))


def _flag(report: VatReport, **change: Any) -> RevisionFlag:
    label = (f"VAT return {_day(report.period_start)} to {_day(report.period_end)}, "
             f"version {report.version}")  # fmt: skip
    return RevisionFlag(subject="VAT_RETURN", subject_id=report.id, label=label,
                        period_start=report.period_start, period_end=report.period_end,
                        prepared_at=report.generated_at, **change)  # fmt: skip


def _values(values: dict[str, Any]) -> str:
    return ", ".join(f"{k} {', '.join(v) if isinstance(v, list) else v}"
                     for k, v in sorted(values.items()))  # fmt: skip


def for_report(report: VatReport, jurisdiction: str) -> list[RevisionFlag]:
    if report.status not in FINISHED:
        return []
    prepared: datetime = report.generated_at
    start, end = report.period_start, report.period_end
    snap = report.snapshot
    used = {c["code"]: c for c in snap.get("codes", [])}
    found: list[RevisionFlag] = []
    for c in all_for(report.legal_entity_id, Kind.VAT_BOX_RULE):
        if datetime.fromisoformat(c.created_at) > prepared and c.effective_from <= start:
            found.append(_flag(report, change="CORRECTION",
                               what=f"Box rule {c.target}: {_values(c.values)}",
                               effective_from=c.effective_from, source=c.source,
                               changed_at=datetime.fromisoformat(c.created_at)))  # fmt: skip
    for c in all_for(report.legal_entity_id, Kind.VAT_CODE):
        figures = {k: v for k, v in c.values.items() if k in FIGURES}
        if (datetime.fromisoformat(c.created_at) > prepared and c.effective_from <= end
                and c.target in used and figures):  # fmt: skip
            found.append(_flag(report, change="CORRECTION",
                               what=f"VAT code {c.target}: {_values(figures)}",
                               effective_from=c.effective_from, source=c.source,
                               changed_at=datetime.fromisoformat(c.created_at)))  # fmt: skip
    pinned = (snap.get("return") or {}).get("rules")
    for v in versions_since("VAT_BOXES", jurisdiction, prepared):
        if pinned and v.version != pinned and v.overlaps(start, end):
            found.append(_flag(report, change="NEW_VERSION",
                               what=f"Box rules {v.version} (the return used {pinned})",
                               effective_from=v.effective_from,
                               source=v.source or "No source recorded",
                               changed_at=v.registered_at))  # fmt: skip
    for v in versions_since("VAT_CODES", jurisdiction, prepared):
        row = used.get(str(v.definition.get("code", "")))
        if row is None or not v.overlaps(start, end):
            continue
        rate, treatment = _rate(v.definition.get("rate")), v.definition.get("treatment")
        if rate != _rate(row.get("rate")) or treatment != row.get("treatment"):
            found.append(_flag(report, change="NEW_VERSION",
                               what=f"VAT code {row['code']}: {v.version}, rate "
                                    f"{v.definition.get('rate')}, {treatment}",
                               effective_from=v.effective_from,
                               source=v.source or "No source recorded",
                               changed_at=v.registered_at))  # fmt: skip
    return sorted(found, key=lambda f: f.changed_at)


def check(ctx: WorkspaceContext, entity_id: UUID) -> list[RevisionFlag]:
    """The flags of the entity's finalised and filed returns (registered with the rules
    module); nothing for someone who may not see VAT reports."""
    if not ctx.can("tax.vat.read", entity_id):
        return []
    entity = get_entity(ctx, entity_id, "tax.vat.read")
    reports = VatReport.objects.filter(legal_entity=entity, status__in=FINISHED)
    return [f for r in reports.order_by("period_start", "version")
            for f in for_report(r, entity.jurisdiction)]  # fmt: skip
