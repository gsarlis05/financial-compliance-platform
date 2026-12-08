"""Reading payroll rule sets (#297): contributions, ceilings and PAYE bands as plain data.

Every value is checked when read, so a malformed seed fails loudly rather than paying someone
wrongly. Engines pin the set's id and values in what they store (``as_refs``).
"""

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from importlib import resources
from typing import Any, Literal

from fcp.core.errors import NotFoundError

from .models import PayrollRuleSet
from .registry import payroll_hash

Payer = Literal["EMPLOYEE", "EMPLOYER"]
Base = Literal["INSURABLE", "GHS", "TOTAL"]
CODES = ("SI", "GHS", "COHESION", "REDUNDANCY", "HRDF", "HOLIDAY")
FILES = ("cy_payroll.json",)


@dataclass(frozen=True)
class Contribution:
    code: str
    payer: Payer
    rate: Decimal
    base: Base
    unless_exempt: bool = False  # the Holiday Fund, unless the employer is exempted


@dataclass(frozen=True)
class Band:
    up_to: Decimal | None  # None: no upper limit
    rate: Decimal


@dataclass(frozen=True)
class PayrollRules:
    id: str
    jurisdiction: str
    effective_from: date
    effective_to: date | None
    monthly_ceiling: Decimal
    annual_ceiling: Decimal
    ghs_annual_cap: Decimal
    contributions: tuple[Contribution, ...]
    bands: tuple[Band, ...]
    tax_deductible: tuple[str, ...]
    thirteenth_own_ceiling: bool
    verified: bool
    verification_note: str
    sources: tuple[dict[str, str], ...]
    # #305: deductible contributions are capped at this share of income (None: no cap), the
    # provident fund's at this share of remuneration; benefits in kind count in these bases
    # (always in taxable income).
    deduction_cap: Decimal | None = None
    provident_fund_cap: Decimal | None = None
    benefits_in_kind_bases: tuple[str, ...] = ()
    content_hash: str = ""  # the rule registry's hash of the set (M9-1)

    def covers(self, day: date) -> bool:
        return self.effective_from <= day and (self.effective_to is None
                                               or day <= self.effective_to)  # fmt: skip

    def as_refs(self) -> dict[str, Any]:
        return {"id": self.id, "verified": self.verified,
                "monthly_ceiling": str(self.monthly_ceiling),
                "ghs_annual_cap": str(self.ghs_annual_cap),
                "contributions": [[c.code, c.payer, str(c.rate), c.base, c.unless_exempt]
                                  for c in self.contributions],
                "bands": [[None if b.up_to is None else str(b.up_to), str(b.rate)]
                          for b in self.bands],
                "deduction_cap": None if self.deduction_cap is None else str(self.deduction_cap),
                "provident_fund_cap": (None if self.provident_fund_cap is None
                                       else str(self.provident_fund_cap)),
                "benefits_in_kind_bases": list(self.benefits_in_kind_bases),
                "hash": self.content_hash}  # fmt: skip


def _fraction(value: str, what: str) -> Decimal:
    rate = Decimal(value)
    if not Decimal(0) <= rate < 1:
        raise ValueError(f"{what}: {value} is not a fraction below 1")
    return rate


def parse(set_id: str, p: dict[str, Any]) -> tuple[Any, ...]:
    """The checked values of a set's ``parameters``."""
    contributions = []
    for c in p["contributions"]:
        if (
            c["code"] not in CODES
            or c["payer"] not in ("EMPLOYEE", "EMPLOYER")
            or c["base"] not in ("INSURABLE", "GHS", "TOTAL")
        ):
            raise ValueError(f"{set_id}: unknown contribution {c}")
        contributions.append(Contribution(c["code"], c["payer"], _fraction(c["rate"], set_id),
                                          c["base"], bool(c.get("unless_exempt"))))  # fmt: skip
    bands = [Band(None if b["up_to"] is None else Decimal(b["up_to"]),
                  _fraction(b["rate"], set_id)) for b in p["income_tax_bands"]]  # fmt: skip
    limits = [b.up_to for b in bands]
    if not bands or limits[-1] is not None or None in limits[:-1]:
        raise ValueError(f"{set_id}: the last band, and only the last, has no upper limit")
    if limits[:-1] != sorted(limits[:-1]):  # type: ignore[type-var]
        raise ValueError(f"{set_id}: bands must go up")
    ceiling = p["insurable_ceiling"]
    return (Decimal(ceiling["monthly"]), Decimal(ceiling["annual"]), Decimal(p["ghs_annual_cap"]),
            tuple(contributions), tuple(bands), tuple(p["tax_deductible_contributions"]),
            bool(p["thirteenth_salary_own_ceiling"]))  # fmt: skip


def parse_extras(set_id: str, p: dict[str, Any]) -> tuple[Decimal | None, Decimal | None,
                                                          tuple[str, ...]]:  # fmt: skip
    """The optional values added by #305: the deduction caps and the benefits in kind bases."""
    caps = [None if p.get(k) is None else _fraction(p[k], set_id)
            for k in ("contribution_deduction_cap", "provident_fund_deduction_cap")]  # fmt: skip
    bases = tuple(p.get("benefits_in_kind_bases", ()))
    if any(b not in ("INSURABLE", "GHS", "TOTAL") for b in bases):
        raise ValueError(f"{set_id}: unknown benefits in kind base in {bases}")
    return caps[0], caps[1], bases


def _view(r: PayrollRuleSet) -> PayrollRules:
    monthly, annual, ghs, contributions, bands, deductible, own = parse(r.id, r.parameters)
    cap, pf_cap, bik = parse_extras(r.id, r.parameters)
    return PayrollRules(r.id, r.jurisdiction, r.effective_from, r.effective_to, monthly, annual,
                        ghs, contributions, bands, deductible, own, r.verified,
                        r.verification_note, tuple(r.sources), cap, pf_cap, bik,
                        payroll_hash(r))  # fmt: skip


def payroll_rule_sets(jurisdiction: str) -> list[PayrollRules]:
    return [_view(r) for r in PayrollRuleSet.objects.filter(jurisdiction=jurisdiction)
            .order_by("effective_from")]  # fmt: skip


def payroll_rules_for(jurisdiction: str, day: date) -> PayrollRules:
    """The payroll rule set in force on ``day``."""
    found = [r for r in payroll_rule_sets(jurisdiction) if r.covers(day)]
    if not found:
        raise NotFoundError(
            f"There are no payroll rules for {jurisdiction} on {day:%d/%m/%Y}. Payroll can be "
            "calculated only for the years whose rates have been entered."
        )
    return found[0]


def payroll_rows() -> list[tuple[str, dict[str, Any]]]:
    """Each payroll rule set in the data files as its id and field values (checked)."""
    found = []
    for name in FILES:
        data = json.loads(resources.files(__package__).joinpath("data", name).read_text())
        for rule in data["rule_sets"]:
            if not rule["sources"]:
                raise ValueError(f"{rule['id']}: every rule set needs at least one source")
            parameters = {k: rule[k] for k in (
                "insurable_ceiling", "ghs_annual_cap", "contributions", "income_tax_bands",
                "tax_deductible_contributions", "thirteenth_salary_own_ceiling",
                "contribution_deduction_cap", "provident_fund_deduction_cap",
                "benefits_in_kind_bases") if k in rule}  # fmt: skip
            parse(rule["id"], parameters)
            parse_extras(rule["id"], parameters)
            found.append((rule["id"], {
                "jurisdiction": data["jurisdiction"],
                "effective_from": date.fromisoformat(rule["effective_from"]),
                "effective_to": (date.fromisoformat(rule["effective_to"])
                                 if rule["effective_to"] else None),
                "parameters": parameters, "sources": rule["sources"],
                "verification_note": rule["verification_note"],
            }))  # fmt: skip
    return found


def payroll_rules_from_data(set_id: str) -> PayrollRules:
    """A payroll rule set as its data file states it, without the database (rule cases, M9-2).
    The professional flag is not in the files: it reads as not verified."""
    for rule_id, values in payroll_rows():
        if rule_id == set_id:
            return _view(PayrollRuleSet(id=rule_id, **values))
    raise NotFoundError(f"There is no payroll rule set {set_id}.")


def seed_payroll(model: Any) -> int:
    """Seed from ``data/<jurisdiction>_payroll.json``; idempotent, never touches verification."""
    for rule_id, values in payroll_rows():
        model.objects.update_or_create(id=rule_id, defaults=values)
    return len(payroll_rows())
