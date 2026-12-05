"""The employee ledger and the monthly return figures (#299), laid out as books
(``fcp.core.export.book``) to view, print (PDF) or export (Excel, CSV).

- **Employee ledger**: per employee, what the books owe them and what was paid, for any period.
  A posted pay run credits the employee with their net pay (its gross, contributions and PAYE are
  shown beside it); a posted net-pay payment of that run debits it. The balance is what is still
  owed (Cr). Only posted entries count, as in the books.
- **Monthly return figures**: for a month's live pay run, per employee and in total, the figures
  the monthly Social Insurance and income tax returns ask for: gross and insurable earnings, the
  employee's and the employer's social insurance and GHS, the employer's funds and PAYE. They are
  shown and exported; nothing is submitted, and the rates are pending verification.
"""

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from importlib import resources
from uuid import UUID

from fcp.core.errors import NotFoundError, ValidationFailedError
from fcp.core.export.book import Block, Book, Cell, Column, Kind, Lang, Section
from fcp.modules.calendar.api import month_end
from fcp.modules.ledger.api import JournalEntry
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .models import Employee, PayRun, PayRunLine, PayRunPayment
from .runs import RunView, run_views
from .services import READ

ZERO = Decimal("0.00")
POSTED = JournalEntry.Status.POSTED


_TEXT = json.loads(resources.files(__package__).joinpath("report_text.json").read_text("utf-8"))
TEXT: dict[str, dict[str, str]] = _TEXT["reports"]
STATUS: dict[str, dict[str, str]] = _TEXT["status"]


def _label(day: date) -> str:
    return f"{day:%m/%Y}"


def _totals(rows: list[list[Cell]], columns: Iterable[int]) -> dict[int, Decimal]:
    totals: dict[int, Decimal] = {}
    for i in columns:
        totals[i] = sum((c for r in rows if isinstance(c := r[i], Decimal)), ZERO)
    return totals


# --- employee ledger ----------------------------------------------------------------------------


@dataclass(frozen=True)
class _Event:
    day: date
    entry: str
    text: str
    gross: Decimal | None
    contributions: Decimal | None
    paye: Decimal | None
    owed: Decimal | None
    paid: Decimal | None

    @property
    def change(self) -> Decimal:
        """Debit minus credit: payments debit, net pay owed credits."""
        return (self.paid or ZERO) - (self.owed or ZERO)


def _events(views: list[RunView], t: dict[str, str]) -> dict[UUID, list[_Event]]:
    found: dict[UUID, list[_Event]] = {}
    for v in views:
        if not v.live or v.entry_status != POSTED:
            continue
        month = _label(v.run.month)
        paid = [p for p in v.payments
                if p.live and p.entry_status == POSTED
                and p.payment.kind == PayRunPayment.Kind.NET]  # fmt: skip
        for ln in v.lines:
            events = found.setdefault(ln.employee_id, [])
            events.append(
                _Event(
                    v.run.pay_date,
                    v.entry_ref,
                    t["pay"].format(month=month),
                    ln.gross,
                    ln.employee_contributions,
                    ln.paye,
                    ln.net,
                    None,
                )
            )
            events += [_Event(p.payment.paid_on, p.entry_ref,
                              t["paid_text"].format(month=month), None, None, None, None,
                              ln.net) for p in paid if ln.employee_id in p.covers]  # fmt: skip
    return found


def employee_ledger(
    ctx: WorkspaceContext, entity_id: UUID, *, date_from: date, date_to: date,
    employee_id: UUID | None = None, lang: Lang = "en",
) -> Book:  # fmt: skip
    """Net pay owed and paid per employee for a period (see the module text)."""
    entity = get_entity(ctx, entity_id, READ)
    if date_to < date_from:
        raise ValidationFailedError("The end of the period is before its start.",
                                    field_errors={"date_to": ["before date_from"]})  # fmt: skip
    staff = Employee.objects.filter(legal_entity_id=entity.id).order_by("code")
    if employee_id is not None:
        staff = staff.filter(id=employee_id)
        if not staff.exists():
            raise NotFoundError("Employee not found.")
    t = TEXT[lang]
    found = list(
        PayRun.objects.filter(legal_entity_id=entity.id, cancelled_at__isnull=True,
                              pay_date__lte=date_to).prefetch_related("lines__employee")
    )  # fmt: skip
    events = _events(run_views(found), t)
    columns = [
        Column(t["date"], "date", 20), Column(t["entry"], "text", 18),
        Column(t["description"], "text", 50), Column(t["gross"], "amount", 26),
        Column(t["contributions"], "amount", 26), Column(t["paye"], "amount", 24),
        Column(t["owed"], "amount", 26), Column(t["paid"], "amount", 26),
        Column(t["balance"], "balance", 30),
    ]  # fmt: skip
    blocks: list[Block] = []
    for e in staff:
        mine = sorted(events.get(e.id, []), key=lambda ev: (ev.day, ev.paid is not None))
        opening = sum((ev.change for ev in mine if ev.day < date_from), ZERO)
        shown = [ev for ev in mine if date_from <= ev.day <= date_to]
        if not shown and not opening and employee_id is None:
            continue
        balance = opening
        rows_t: list[list[Cell]] = []
        for ev in shown:
            balance += ev.change
            rows_t.append([ev.day, ev.entry, ev.text, ev.gross, ev.contributions, ev.paye,
                         ev.owed, ev.paid, balance])  # fmt: skip
        blocks.append(Block(f"{e.code} · {e.name}", rows_t, _totals(rows_t, range(3, 8)),
                            opening, balance))  # fmt: skip
    section = Section(t["employees"], blocks, t["ledger_note"])
    return Book(entity.legal_name, t["ledger"], date_from, date_to, columns, [section])


# --- the monthly return figures ----------------------------------------------------------------


def _amount(line: PayRunLine, code: str, payer: str, field: str = "amount") -> Decimal:
    found = next((c for c in line.contributions
                  if c["code"] == code and c["payer"] == payer), None)  # fmt: skip
    return Decimal(found[field]) if found else ZERO


# The columns of the return figures: key, kind, width and the value of a pay run line.
FIGURES: list[tuple[str, Kind, int, Callable[[PayRunLine], Cell]]] = [
    ("code", "text", 14, lambda ln: ln.employee.code),
    ("name", "text", 26, lambda ln: ln.employee.name),
    ("si_no", "text", 20, lambda ln: ln.employee.social_insurance_no),
    ("tic", "text", 22, lambda ln: ln.employee.tax_id),
    ("gross", "amount", 20, lambda ln: ln.gross),
    ("insurable", "amount", 20, lambda ln: _amount(ln, "SI", "EMPLOYEE", "base")),
    ("si_ee", "amount", 18, lambda ln: _amount(ln, "SI", "EMPLOYEE")),
    ("si_er", "amount", 18, lambda ln: _amount(ln, "SI", "EMPLOYER")),
    ("ghs_ee", "amount", 18, lambda ln: _amount(ln, "GHS", "EMPLOYEE")),
    ("ghs_er", "amount", 18, lambda ln: _amount(ln, "GHS", "EMPLOYER")),
    ("cohesion", "amount", 18, lambda ln: _amount(ln, "COHESION", "EMPLOYER")),
    ("redundancy", "amount", 22, lambda ln: _amount(ln, "REDUNDANCY", "EMPLOYER")),
    ("hrdf", "amount", 16, lambda ln: _amount(ln, "HRDF", "EMPLOYER")),
    ("holiday", "amount", 18, lambda ln: _amount(ln, "HOLIDAY", "EMPLOYER")),
    ("paye", "amount", 18, lambda ln: ln.paye),
]  # fmt: skip


def monthly_figures(ctx: WorkspaceContext, entity_id: UUID, month: date, lang: Lang = "en") -> Book:
    """The month's figures for the Social Insurance and income tax returns (never submitted)."""
    entity = get_entity(ctx, entity_id, READ)
    first = month.replace(day=1)
    candidates = list(
        PayRun.objects.filter(legal_entity_id=entity.id, month=first, cancelled_at__isnull=True)
        .prefetch_related("lines__employee")
    )  # fmt: skip
    live = [v for v in run_views(candidates) if v.live]
    if not live:
        raise NotFoundError(f"There is no pay run for {_label(first)}.")
    view = live[0]
    t = TEXT[lang]
    fields = FIGURES
    columns = [Column(t[key], kind, width) for key, kind, width, _ in fields]
    rows: list[list[Cell]] = [[get(ln) for *_, get in fields] for ln in view.lines]
    totals = _totals(rows, [i for i, (_, kind, _, _) in enumerate(fields) if kind == "amount"])
    rules = view.run.rules
    verified = (t["verified"].format(rules=rules.get("id", ""))
                + ("" if rules.get("verified") else " " + t["pending"]))  # fmt: skip
    note = t["figures_note"].format(month=_label(first), entry=view.entry_ref or t["draft"],
                                    status=STATUS[lang].get(view.entry_status, ""),
                                    verified=verified)  # fmt: skip
    block = Block(t["employees"], rows, totals)
    section = Section(t["figures_title"].format(month=_label(first)), [block], note)
    return Book(entity.legal_name, t["figures"], first, month_end(first), columns, [section],
                str(rules.get("id", "")))  # fmt: skip
