"""VAT due dates for the tax calendar (M9-6, #319).

For each VAT period: the return to file and, once a return is finalised, the payment of its Box
5. The due date comes from a sourced due-date rule when one is entered; otherwise from the date
the owner entered on the return; otherwise it is not known, with the reason. The return is done
when it is marked filed; the payment is paid when a posted payment entry matches it.

A payment matches when it is a posted entry dated after the period that debits the output VAT
account with the settlement code by exactly the amount payable, is not the period's prepared
settlement entry and is not reversed. Each entry pays one period, the earliest it matches.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from typing import Any
from uuid import UUID

from fcp.modules.ledger.api import vat_lines
from fcp.modules.registers.api import DueItem, DueStatus, period_label
from fcp.modules.taxrules.api import DueRule, due_rule
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .models import VatReport
from .report import SETTLEMENT
from .services import final_return, period_list

READ = "tax.vat.read"
CENT = Decimal("0.01")
SHOWN = (VatReport.Status.FINALISED, VatReport.Status.FILED)


@dataclass(frozen=True)
class _Paid:
    entry_id: UUID
    ref: str
    on: date
    amount: Decimal


def _current(rows: list[dict[str, Any]], entity_id: UUID) -> dict[date, VatReport]:
    """Per period, the return that stands: the latest finalised or filed one; a filed one stays
    while its amendment is prepared."""
    found: dict[date, VatReport] = {}
    for r in VatReport.objects.filter(legal_entity_id=entity_id).order_by("period_start",
                                                                          "version"):  # fmt: skip
        if r.status in SHOWN or (r.status == VatReport.Status.SUPERSEDED and r.filed_on):
            found[r.period_start] = r
    return {row["start"]: found[row["start"]] for row in rows if row["start"] in found}


def _payments(ctx: WorkspaceContext, entity_id: UUID, after: date, today: date,
              skip: set[UUID]) -> list[_Paid]:  # fmt: skip
    """Posted entries paying output VAT with the settlement code, reversals netted away."""
    if today <= after:
        return []
    nets: dict[UUID, Decimal] = defaultdict(Decimal)
    seen: dict[UUID, tuple[str, date]] = {}
    for ln in vat_lines(ctx, entity_id, date_from=after + timedelta(days=1), date_to=today):
        if ln.treatment != SETTLEMENT or ln.vat_role != "OUTPUT" or ln.entry_id in skip:
            continue
        nets[ln.entry_id] += ln.net_debit
        seen[ln.entry_id] = (ln.entry_ref, ln.accounting_date)
    found = [_Paid(e, seen[e][0], seen[e][1], n.quantize(CENT)) for e, n in nets.items()]
    found.sort(key=lambda p: (p.on, p.ref))
    live: list[_Paid] = []
    for p in found:
        undo = next((x for x in live if p.amount == -x.amount), None) if p.amount < 0 else None
        if undo is not None:
            live.remove(undo)  # a reversal (or a refund of the same amount) cancels it
        elif p.amount > 0:
            live.append(p)
    return live


def _due(jurisdiction: str, obligation: str, report: VatReport | None,
         end: date) -> dict[str, Any]:  # fmt: skip
    found = due_rule(jurisdiction, obligation, end)
    if isinstance(found, DueRule):
        return {"due_date": found.due(end), "basis": "RULE", "rule": found.as_ref(),
                "unknown_reason": ""}  # fmt: skip
    why = {"unknown_reason": found.reason, "unknown_reason_el": found.reason_el}
    if report is not None and report.due_date:
        return {"due_date": report.due_date, "basis": "ENTERED", "rule": None, **why}
    return {"due_date": None, "basis": "UNKNOWN", "rule": None, **why}


def items(ctx: WorkspaceContext, entity_id: UUID, today: date) -> list[DueItem]:
    """The VAT return of each period and the payment of each finalised return."""
    if not ctx.can(READ, entity_id):
        return []
    entity = get_entity(ctx, entity_id, READ)
    rows = period_list(ctx, entity.id, today)
    if not rows:
        return []
    reports = _current(rows, entity.id)
    paid: list[_Paid] = []
    matching = ctx.can("reports.read", entity.id)
    if reports and matching:
        paid = _payments(ctx, entity.id, min(r.period_end for r in reports.values()), today,
                         {r.settlement_entry_id for r in reports.values()
                          if r.settlement_entry_id})  # fmt: skip
    out: list[DueItem] = []
    for row in sorted(rows, key=lambda x: x["start"]):
        start, end = row["start"], row["end"]
        report = reports.get(start)
        period, period_el = period_label(start, end), period_label(start, end, "el")
        base: dict[str, Any] = {"period_start": start, "period_end": end, "nature": "COMMITTED",
                                "audience": READ}  # fmt: skip
        if report is None:
            out.append(DueItem(
                key=f"VAT_RETURN:{start}", obligation="VAT_RETURN", label=f"VAT return, {period}",
                label_el=f"Δήλωση ΦΠΑ, {period_el}",
                **_due(entity.jurisdiction, "VAT_RETURN", row["report"], end), amount=None,
                subject_type="vat_period", subject_id=start.isoformat(), subject_label=period,
                subject_label_el=period_el, status="OPEN",
                notes=("Not yet finalised." if row["report"] else "Not yet prepared.",),
                notes_el=("Δεν έχει ακόμη οριστικοποιηθεί." if row["report"]
                          else "Δεν έχει ακόμη ετοιμαστεί.",),
                **base,
            ))  # fmt: skip
            continue
        version = report.version
        subject: dict[str, Any] = {"subject_type": "vat_report", "subject_id": str(report.id),
                   "subject_label": f"VAT return {period}, version {version}",
                   "subject_label_el": f"Δήλωση ΦΠΑ {period_el}, έκδοση {version}"}  # fmt: skip
        amending = report.status == VatReport.Status.SUPERSEDED
        notes = ("An amended version is being prepared.",) if amending else ()
        notes_el = ("Ετοιμάζεται τροποποιημένη έκδοση.",) if amending else ()
        out.append(DueItem(
            key=f"VAT_RETURN:{start}", obligation="VAT_RETURN", label=f"VAT return, {period}",
            label_el=f"Δήλωση ΦΠΑ, {period_el}",
            **_due(entity.jurisdiction, "VAT_RETURN", report, end), amount=None,
            status="DONE" if report.filed_on else "OPEN", done_on=report.filed_on,
            notes=notes, notes_el=notes_el, **subject, **base,
        ))  # fmt: skip
        final = final_return(report)
        if final is None:
            continue
        box5 = next(Decimal(b["amount"]) for b in final["boxes"] if b["box"] == "5")
        payable = box5 if box5 > 0 else Decimal(0)
        status: DueStatus = "OPEN"
        done_on, ref, more, more_el = None, "", list(notes), list(notes_el)
        if payable == 0:
            status = "NOTHING_DUE"
            more.append("Refundable: nothing to pay." if box5 < 0 else "Nil return.")
            more_el.append("Επιστρεπτέο: τίποτα για πληρωμή." if box5 < 0 else "Μηδενική δήλωση.")  # noqa: RUF001
        else:
            match = next((p for p in paid if p.on > end and p.amount == payable), None)
            if match is not None:
                paid.remove(match)
                status, done_on, ref = "PAID", match.on, match.ref
            elif not matching:
                more.append("Payments are matched for users who may read the ledger.")
                more_el.append("Οι πληρωμές αντιστοιχίζονται για χρήστες που μπορούν να διαβάσουν "  # noqa: RUF001
                               "το καθολικό.")  # fmt: skip
        out.append(DueItem(
            key=f"VAT_PAYMENT:{start}", obligation="VAT_PAYMENT", label=f"VAT payment, {period}",
            label_el=f"Πληρωμή ΦΠΑ, {period_el}",
            **_due(entity.jurisdiction, "VAT_PAYMENT", report, end), amount=payable,
            status=status, done_on=done_on, payment_ref=ref, notes=tuple(more),
            notes_el=tuple(more_el),
            **subject, **base,
        ))  # fmt: skip
    return out
