"""Due-date rules of the tax calendar (M9-6, #319): sourced, versioned data.

A rule states when an obligation of a period falls due: a number of months after the period's
last month, on a day of that month (or its last day). A rule is entered only with a source that
was read: its URL and a locator. An obligation without a rule is listed with the reason, and the
calendar says its date is not known; a date is never taken from memory.

Corporate tax instalments and the final payment are not here: their dates are part of the
corporate tax rule sets (``rules.py``), with those rule sets' sources.
"""

import json
from calendar import monthrange
from dataclasses import dataclass
from datetime import date
from functools import cache
from importlib import resources
from typing import Any

from fcp.core import reviews
from fcp.modules.rules.api import RuleCitation, RuleVersion, rules_hash

OBLIGATIONS = ("VAT_RETURN", "VAT_PAYMENT", "PAYROLL_SI", "PAYROLL_PAYE")
LAST = "LAST"


@dataclass(frozen=True)
class DueRule:
    id: str
    jurisdiction: str
    obligation: str
    effective_from: date  # for periods ending on or after this date
    effective_to: date | None
    months_after: int  # months after the period's last month
    day: int | str  # a day of that month, or LAST
    sources: tuple[dict[str, str], ...]

    def definition(self) -> dict[str, Any]:
        return {"obligation": self.obligation, "effective_from": self.effective_from,
                "months_after": self.months_after, "day": str(self.day)}  # fmt: skip

    @property
    def content_hash(self) -> str:
        return rules_hash(self.definition())

    def covers(self, period_end: date) -> bool:
        ended = self.effective_to is None or period_end <= self.effective_to
        return self.effective_from <= period_end and ended

    def due(self, period_end: date) -> date:
        """The due date of a period that ends on ``period_end``."""
        months = period_end.year * 12 + period_end.month - 1 + self.months_after
        year, month = divmod(months, 12)
        last = monthrange(year, month + 1)[1]
        return date(year, month + 1, last if self.day == LAST else min(int(self.day), last))

    def as_ref(self) -> dict[str, Any]:
        return {"id": self.id, "hash": self.content_hash,
                "sources": [dict(s) for s in self.sources]}  # fmt: skip


@dataclass(frozen=True)
class Unknown:
    """An obligation without a rule: the reason the date is not known."""

    obligation: str
    reason: str
    reason_el: str = ""  # the reason in Greek, for the Greek screen


def _rule(jurisdiction: str, r: dict[str, Any]) -> DueRule:
    if r["obligation"] not in OBLIGATIONS:
        raise ValueError(f"{r['id']}: unknown obligation {r['obligation']!r}")
    sources = tuple(r.get("sources", ()))
    if not sources or not all(s.get("url") and s.get("locator") for s in sources):
        raise ValueError(f"{r['id']}: a due-date rule needs a source with its URL and locator")
    day = r["day"]
    if day != LAST and not (isinstance(day, int) and 1 <= day <= 31):
        raise ValueError(f"{r['id']}: the day is 1 to 31 or LAST")
    months = int(r["months_after"])
    if not 0 <= months <= 24:
        raise ValueError(f"{r['id']}: months_after is 0 to 24")
    return DueRule(
        id=r["id"], jurisdiction=jurisdiction, obligation=r["obligation"],
        effective_from=date.fromisoformat(r["effective_from"]),
        effective_to=date.fromisoformat(r["effective_to"]) if r.get("effective_to") else None,
        months_after=months, day=day, sources=sources,
    )  # fmt: skip


def parse(data: dict[str, Any]) -> tuple[tuple[DueRule, ...], dict[str, Unknown]]:
    """The rules and the unknown obligations of a data file, checked."""
    jurisdiction = data["jurisdiction"]
    rules = tuple(_rule(jurisdiction, r) for r in data["rules"])
    for a in rules:
        for b in rules:
            if a.id < b.id and a.obligation == b.obligation and _overlap(a, b):
                raise ValueError(f"{a.id} and {b.id} overlap")
    unknown = {u["obligation"]: Unknown(u["obligation"], u["reason"], u.get("reason_el", ""))
               for u in data["unknown"]}  # fmt: skip
    for o in OBLIGATIONS:
        if o not in unknown and not any(r.obligation == o for r in rules):
            raise ValueError(f"{jurisdiction}: {o} has neither a rule nor a reason")
    return rules, unknown


def _overlap(a: DueRule, b: DueRule) -> bool:
    return ((a.effective_to is None or b.effective_from <= a.effective_to)
            and (b.effective_to is None or a.effective_from <= b.effective_to))  # fmt: skip


@cache
def _data() -> dict[str, tuple[tuple[DueRule, ...], dict[str, Unknown]]]:
    files = resources.files(__package__).joinpath("data")
    found = {}
    for name in ("cy_due_dates.json",):
        data = json.loads(files.joinpath(name).read_text("utf-8"))
        found[data["jurisdiction"]] = parse(data)
    return found


def due_rule(jurisdiction: str, obligation: str, period_end: date) -> DueRule | Unknown:
    """The rule in force for a period ending on ``period_end``, or why the date is not known."""
    rules, unknown = _data().get(jurisdiction, ((), {}))
    for r in rules:
        if r.obligation == obligation and r.covers(period_end):
            return r
    if obligation in unknown:
        return unknown[obligation]
    return Unknown(obligation, f"No due-date rule for {jurisdiction} covers a period ending on "
                               f"{period_end:%d/%m/%Y}.",
                   f"Κανένας κανόνας ημερομηνίας λήξης για {jurisdiction} δεν καλύπτει περίοδο που "  # noqa: RUF001
                   f"λήγει στις {period_end:%d/%m/%Y}.")  # fmt: skip


def due_date_versions() -> list[RuleVersion]:
    """The due-date rules as versions in the rule registry (M9-1)."""
    return [RuleVersion(kind="DUE_DATES", version=r.id, jurisdiction=r.jurisdiction,
                        effective_from=r.effective_from, effective_to=r.effective_to,
                        definition=r.definition(), review_subject=reviews.due_dates(j),
                        citations=tuple(RuleCitation(title=s.get("title", ""),
                                                     publisher=s.get("publisher", ""),
                                                     url=s["url"], locator=s["locator"],
                                                     note=s.get("note", "")) for s in r.sources))
            for j, (rules, _) in sorted(_data().items()) for r in rules]  # fmt: skip
