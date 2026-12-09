"""The tax calendar fed from computations (M9-6, #319).

The modules that own a computation register a source here (``register_due_source``): VAT returns
(``tax``), pay runs (``payroll``) and corporate tax (``projections``). Each gives one item per
due date per computation, derived on read from the computation as it stands, so generating them
again gives the same items (AC-R7). An item carries the rule its due date comes from, with that
rule's sources, or says that the date is not known and why. It is paid when the matching payment
is posted. Manual tax payments (M3-5) stay as they are and are listed beside these items.

This module imports none of the owning modules: they register with it.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal
from typing import Any, Literal
from uuid import UUID

from fcp.modules.tenancy.api import WorkspaceContext

Basis = Literal["RULE", "ENTERED", "UNKNOWN"]
Status = Literal["OPEN", "DONE", "PAID", "NOTHING_DUE"]

OBLIGATIONS = ("VAT_RETURN", "VAT_PAYMENT", "CIT_INSTALMENT", "CIT_FINAL", "PAYROLL_SI",
               "PAYROLL_PAYE")  # fmt: skip


@dataclass(frozen=True)
class DueItem:
    """One due date of one computation."""

    key: str  # stable: the obligation, the computation and the due date's place in it
    obligation: str  # one of OBLIGATIONS
    label: str  # e.g. "VAT payment, 01/01/2026 to 31/03/2026"
    period_start: date
    period_end: date
    due_date: date | None  # None: not known
    basis: Basis  # RULE: from a sourced rule; ENTERED: entered by a person; UNKNOWN
    rule: dict[str, Any] | None  # the rule's id, hash and sources (basis RULE)
    unknown_reason: str  # why the date is not known (basis UNKNOWN)
    amount: Decimal | None  # None: the computation gives none (e.g. a return to file)
    nature: Literal["COMMITTED", "EXPECTED"]  # EXPECTED: from a forecast
    subject_type: str  # vat_report | pay_run | projection | tax_rule_set
    subject_id: str
    subject_label: str
    status: Status
    done_on: date | None = None  # filed or paid on
    payment_ref: str = ""  # the posted entry that paid it
    audience: str = ""  # the permission needed to see it
    notes: tuple[str, ...] = field(default=())
    # The same texts in Greek, for the Greek screen (empty: the English applies).
    label_el: str = ""
    unknown_reason_el: str = ""
    subject_label_el: str = ""
    notes_el: tuple[str, ...] = field(default=())

    def as_dict(self) -> dict[str, Any]:
        return {
            "key": self.key, "obligation": self.obligation, "label": self.label,
            "period_start": self.period_start, "period_end": self.period_end,
            "due_date": self.due_date, "basis": self.basis, "rule": self.rule,
            "unknown_reason": self.unknown_reason,
            "amount": None if self.amount is None else f"{self.amount:.2f}",
            "nature": self.nature, "subject_type": self.subject_type,
            "subject_id": self.subject_id, "subject_label": self.subject_label,
            "status": self.status, "done_on": self.done_on, "payment_ref": self.payment_ref,
            "notes": list(self.notes), "label_el": self.label_el,
            "unknown_reason_el": self.unknown_reason_el,
            "subject_label_el": self.subject_label_el, "notes_el": list(self.notes_el),
        }  # fmt: skip


Source = Callable[[WorkspaceContext, UUID, date], list[DueItem]]
_SOURCES: dict[str, Source] = {}


def register_due_source(name: str, source: Source) -> None:
    """Called by an owning module's ``AppConfig.ready``. A source returns nothing for a user
    without the permission its items need."""
    _SOURCES[name] = source


def due_items(ctx: WorkspaceContext, entity_id: UUID, today: date) -> list[DueItem]:
    """Every source's items, by due date (unknown dates last), then label."""
    found = [item for name in sorted(_SOURCES) for item in _SOURCES[name](ctx, entity_id, today)]
    return sorted(found, key=lambda i: (i.due_date is None, i.due_date or date.max, i.label,
                                        i.key))  # fmt: skip


def period_label(start: date, end: date, language: str = "en") -> str:
    between = "έως" if language == "el" else "to"
    return f"{start:%d/%m/%Y} {between} {end:%d/%m/%Y}"
