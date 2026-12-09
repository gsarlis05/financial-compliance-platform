"""Payroll due dates for the tax calendar (M9-6, #319).

For each posted pay run: the payment of its contributions (social insurance and the other
contributions paid to the authorities, not the provident fund) and of its PAYE. The due date
comes from a sourced due-date rule when one is entered, otherwise it is not known, with the
reason. An item is paid when the run's payment of that kind is posted.
"""

from datetime import date
from decimal import Decimal
from uuid import UUID

from fcp.modules.calendar.api import month_end
from fcp.modules.ledger.api import JournalEntry
from fcp.modules.registers.api import DueItem, DueStatus, period_label
from fcp.modules.taxrules.api import DueRule, due_rule
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .calc import PROVIDENT, ZERO
from .models import PayRunPayment
from .runs import RunView, runs
from .services import READ

KINDS = (("PAYROLL_SI", PayRunPayment.Kind.CONTRIBUTIONS, "Contributions", "Εισφορές"),
         ("PAYROLL_PAYE", PayRunPayment.Kind.PAYE, "PAYE", "ΠΑΥΕ"))  # fmt: skip


def _amount(view: RunView, kind: str) -> Decimal:
    if kind == PayRunPayment.Kind.PAYE:
        return view.run.paye
    return sum((t.total for t in view.by_code if t.code != PROVIDENT), ZERO)


def items(ctx: WorkspaceContext, entity_id: UUID, today: date) -> list[DueItem]:
    """Contributions and PAYE of each posted pay run."""
    if not ctx.can(READ, entity_id):
        return []
    entity = get_entity(ctx, entity_id, READ)
    out: list[DueItem] = []
    for view in runs(ctx, entity.id):
        if not view.live or view.entry_status != JournalEntry.Status.POSTED:
            continue
        start = view.run.month
        end = month_end(start)
        month = f"{start:%m/%Y}"
        for obligation, kind, what, what_el in KINDS:
            amount = _amount(view, kind)
            rule = due_rule(entity.jurisdiction, obligation, end)
            known = isinstance(rule, DueRule)
            paid = next((p for p in view.payments if p.payment.kind == kind and p.live
                         and p.entry_status == JournalEntry.Status.POSTED), None)  # fmt: skip
            status: DueStatus = "NOTHING_DUE" if amount <= 0 else "PAID" if paid else "OPEN"
            out.append(DueItem(
                key=f"{obligation}:{view.run.id}", obligation=obligation,
                label=f"{what} of pay run {month}", period_start=start, period_end=end,
                label_el=f"{what_el} της μισθοδοσίας {month}",
                due_date=rule.due(end) if isinstance(rule, DueRule) else None,
                basis="RULE" if known else "UNKNOWN",
                rule=rule.as_ref() if isinstance(rule, DueRule) else None,
                unknown_reason="" if isinstance(rule, DueRule) else rule.reason,
                unknown_reason_el="" if isinstance(rule, DueRule) else rule.reason_el,
                amount=amount, nature="COMMITTED", subject_type="pay_run",
                subject_id=str(view.run.id), subject_label=f"Pay run {month}",
                subject_label_el=f"Μισθοδοσία {month}", status=status,
                done_on=paid.payment.paid_on if paid and status == "PAID" else None,
                payment_ref=paid.entry_ref if paid and status == "PAID" else "",
                audience=READ, notes=(f"Covers {period_label(start, end)}.",),
                notes_el=(f"Καλύπτει {period_label(start, end, 'el')}.",),
            ))  # fmt: skip
    return out
