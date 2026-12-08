"""Flags: "rules revised since this was prepared" (M9-5, #318; brief 28; ADR-0090).

A finished computation keeps the rules it was prepared with: its figures never change. When a rule
that covers its period changes afterwards, it is **flagged**, with the change, its date and its
source, so that the person can decide whether to prepare an amendment.

The flags are worked out when they are read, from records that never change: an entity's rule
corrections (ADR-0072) and the registry's rule versions (ADR-0087), each with the time it was
recorded. A flag therefore appears in the same request as the correction that causes it, and can
never be lost or go stale. The module that owns a computation knows what covers its period, so it
registers a check here (``register_revision_check``); this module imports none of them.
"""

from collections.abc import Callable
from dataclasses import asdict, dataclass
from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from .models import RuleSource, RuleVersion

Change = Literal["CORRECTION", "NEW_VERSION"]


@dataclass(frozen=True)
class RevisionFlag:
    """One change under one finished computation."""

    subject: Literal["VAT_RETURN", "PAY_RUN"]
    subject_id: UUID
    label: str  # e.g. "VAT return 01/01/2026 to 31/03/2026, version 1"
    period_start: date
    period_end: date
    prepared_at: datetime
    change: Change
    what: str  # e.g. "VAT code S19: rate 0.2000"
    effective_from: date | None
    source: str
    changed_at: datetime

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass(frozen=True)
class NewVersion:
    """A rule version recorded in the registry, as a check reads it."""

    pack: str
    version: str
    effective_from: date | None
    effective_to: date | None
    definition: dict[str, Any]
    source: str
    registered_at: datetime

    def overlaps(self, start: date, end: date) -> bool:
        return (self.effective_from is None or self.effective_from <= end) and (
            self.effective_to is None or self.effective_to >= start
        )


Check = Callable[[Any, UUID], list[RevisionFlag]]
_CHECKS: list[Check] = []


def register_revision_check(check: Check) -> None:
    """``check(ctx, entity_id)``: the flags of the entity's finished computations it owns."""
    if check not in _CHECKS:
        _CHECKS.append(check)


def flags(ctx: Any, entity_id: UUID) -> list[RevisionFlag]:
    found = [f for check in _CHECKS for f in check(ctx, entity_id)]
    return sorted(found, key=lambda f: (f.period_start, f.label, f.changed_at))


def versions_since(kind: str, jurisdiction: str, after: datetime) -> list[NewVersion]:
    """The versions of ``<jurisdiction>.<kind>`` recorded after ``after``, with their source."""
    rows = list(RuleVersion.objects.filter(pack=f"{jurisdiction}.{kind}", registered_at__gt=after)
                .order_by("registered_at"))  # fmt: skip
    titles = {s.id: s.title for s in RuleSource.objects.filter(
        id__in={c["source"] for r in rows for c in r.citations})}  # fmt: skip
    return [
        NewVersion(
            r.pack,
            r.version,
            r.effective_from,
            r.effective_to,
            dict(r.definition),
            "; ".join(
                f"{titles.get(c['source'], c['source'])}"
                f"{', ' + c['locator'] if c.get('locator') else ''}"
                for c in r.citations
            ),
            r.registered_at,
        )
        for r in rows
    ]
