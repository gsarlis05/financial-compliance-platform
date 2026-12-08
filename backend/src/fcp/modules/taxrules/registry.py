"""Corporate tax and payroll rule sets as versions in the rule registry (M9-1, #314).

The definition hashed is what decides a computation: for corporate tax the rate, the loss
carry-forward, the tax year and the payment dates; for payroll the whole ``parameters``. Engines
pin the same hash with the values they used (``as_refs``), so a stored run can be checked against
the registry (AC-R1).
"""

from typing import Any

from fcp.core import reviews
from fcp.modules.rules.api import RuleCitation, RuleVersion, rules_hash

from .models import PayrollRuleSet, TaxRuleSet


def cit_definition(r: TaxRuleSet) -> dict[str, Any]:
    return {"tax": r.tax, "effective_from": r.effective_from, "rate": r.rate,
            "loss_carryforward_years": r.loss_carryforward_years,
            "tax_year_start_month": r.tax_year_start_month,
            "instalments": [[int(i["month"]), int(i["day"]), str(i["share"])]
                            for i in r.provisional_instalments],
            "final_payment": [r.final_payment_year_offset, r.final_payment_month,
                              r.final_payment_day]}  # fmt: skip


def cit_hash(r: TaxRuleSet) -> str:
    return rules_hash(cit_definition(r))


def payroll_definition(r: PayrollRuleSet) -> dict[str, Any]:
    return {"effective_from": r.effective_from, "parameters": r.parameters}


def payroll_hash(r: PayrollRuleSet) -> str:
    return rules_hash(payroll_definition(r))


def _citations(sources: list[dict[str, Any]]) -> tuple[RuleCitation, ...]:
    return tuple(RuleCitation(title=s.get("title", ""), publisher=s.get("publisher", ""),
                              url=s.get("url", ""), locator=s.get("locator", ""),
                              note=s.get("note", "")) for s in sources)  # fmt: skip


def corporate_tax_versions() -> list[RuleVersion]:
    return [RuleVersion(kind="CORPORATE_INCOME_TAX", version=r.id, jurisdiction=r.jurisdiction,
                        effective_from=r.effective_from, effective_to=r.effective_to,
                        definition=cit_definition(r),
                        review_subject=reviews.corporate_tax(r.jurisdiction),
                        citations=_citations(r.sources), verified=r.verified)
            for r in TaxRuleSet.objects.order_by("jurisdiction", "effective_from")]  # fmt: skip


def payroll_versions() -> list[RuleVersion]:
    return [RuleVersion(kind="PAYROLL", version=r.id, jurisdiction=r.jurisdiction,
                        effective_from=r.effective_from, effective_to=r.effective_to,
                        definition=payroll_definition(r),
                        review_subject=reviews.payroll(r.jurisdiction),
                        citations=_citations(r.sources), verified=r.verified)
            for r in PayrollRuleSet.objects.order_by("jurisdiction", "effective_from")]  # fmt: skip
