"""Corporate tax due dates for the tax calendar (M9-6, #319).

For the last and the current tax year: each provisional instalment and the final payment, on the
dates of the corporate tax rule set of that year (with its sources). The amount is the income tax
paid in that month by the latest published projection that covers it (a forecast); without one
the amount is not given. An item is paid when a tax payment entered by hand for corporate tax
with the same due date is marked paid.
"""

from datetime import date
from decimal import Decimal
from typing import Any
from uuid import UUID

from fcp.core.errors import NotFoundError
from fcp.modules.calendar.api import month_start
from fcp.modules.registers.api import DueItem, tax_payments
from fcp.modules.taxrules.api import TaxRules, rules_for
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .assumptions import READ
from .outlook import covering, forecast_values

PAID_BY_HAND = "registers.commitment.read"


def _rule(r: TaxRules) -> dict[str, Any]:
    return {"id": r.id, "hash": r.content_hash, "sources": [dict(s) for s in r.sources]}


def _amounts(ctx: WorkspaceContext, entity_id: UUID,
             months: list[date]) -> tuple[dict[date, Decimal], str, str, str]:  # fmt: skip
    run = covering(ctx, entity_id, months)
    if run is None:
        return {}, "", "", ""
    paid = forecast_values(run).get("CF.TAX_PAID", {})
    return ({m: -v for m, v in paid.items()}, f"Projection of {run.created_at:%d/%m/%Y}",
            f"Προβολή της {run.created_at:%d/%m/%Y}", str(run.id))  # fmt: skip


def items(ctx: WorkspaceContext, entity_id: UUID, today: date) -> list[DueItem]:
    """Instalments and final payment of the last and the current tax year."""
    if not ctx.can(READ, entity_id):
        return []
    entity = get_entity(ctx, entity_id, READ)
    dues: list[tuple[str, int, int, date, TaxRules]] = []
    for year in (today.year - 1, today.year):
        try:
            rules = rules_for(entity.jurisdiction, date(year, 1, 1), entity_id=entity.id)
        except NotFoundError:
            continue
        for n, (on, _share) in enumerate(rules.instalment_dates(year), start=1):
            dues.append(("CIT_INSTALMENT", year, n, on, rules))
        dues.append(("CIT_FINAL", year, 0, rules.final_payment_date(year), rules))
    if not dues:
        return []
    amounts, label, label_el, run_id = _amounts(
        ctx, entity.id, sorted({month_start(d[3]) for d in dues})
    )
    by_hand = {}
    if ctx.can(PAID_BY_HAND, entity.id):
        by_hand = {t.due_date: t for t in tax_payments(ctx, entity.id)
                   if t.kind == "CORPORATE_TAX" and t.paid_on}  # fmt: skip
    out = []
    for obligation, year, n, on, rules in dues:
        start, end = rules.tax_year(year)
        amount = amounts.get(month_start(on))
        what = (f"Corporate tax {year}, provisional instalment {n}" if n
                else f"Corporate tax {year}, final payment")  # fmt: skip
        what_el = (f"Εταιρικός φόρος {year}, προσωρινή δόση {n}" if n
                   else f"Εταιρικός φόρος {year}, τελική πληρωμή")  # fmt: skip
        paid = by_hand.get(on)
        notes, notes_el = [], []
        if amount is None and not label:
            notes.append("Publish a projection to see the amount.")
            notes_el.append("Δημοσιεύστε μια προβολή για να δείτε το ποσό.")  # noqa: RUF001
        elif amount is None:
            notes.append("The projection has no tax payment in this month.")
            notes_el.append("Η προβολή δεν έχει πληρωμή φόρου σε αυτόν τον μήνα.")  # noqa: RUF001
        if paid is None:
            notes.append("Mark the payment paid under tax payments entered by hand.")
            notes_el.append("Σημειώστε την πληρωμή ως εξοφλημένη στις φορολογικές πληρωμές που "
                            "καταχωρείτε χειροκίνητα.")  # fmt: skip
        out.append(DueItem(
            key=f"{obligation}:{year}:{n}", obligation=obligation, label=what, label_el=what_el,
            period_start=start, period_end=end, due_date=on, basis="RULE", rule=_rule(rules),
            unknown_reason="", amount=amount, nature="EXPECTED",
            subject_type="projection" if label else "tax_rule_set",
            subject_id=run_id or rules.id, subject_label=label or f"Corporate tax rules {rules.id}",
            subject_label_el=label_el or f"Κανόνες εταιρικού φόρου {rules.id}",
            status="PAID" if paid else "OPEN", done_on=paid.paid_on if paid else None,
            payment_ref=paid.reference if paid else "", audience=READ, notes=tuple(notes),
            notes_el=tuple(notes_el),
        ))  # fmt: skip
    return out
