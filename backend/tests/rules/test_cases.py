"""Rule cases (M9-2, #315; AC-R3): every case runs against the version it names, and changing a
rule value so that a case no longer holds fails them. Synthetic figures."""

import json
from decimal import Decimal
from typing import Any

import pytest
from pydantic import ValidationError

from fcp.modules.rules import cases
from fcp.modules.rules.cases import Case, CaseSource, run, run_all, schema
from fcp.modules.taxrules import payroll_rules

from ..ledger.conftest import books

pytestmark = pytest.mark.django_db
__all__ = ["books"]
PACKS = {"CY.VAT_CODES", "CY.VAT_BOXES", "CY.CORPORATE_INCOME_TAX", "CY.PAYROLL"}


def test_every_case_passes_against_its_version() -> None:
    results = run_all()
    assert {r.case.pack for r in results} == PACKS
    failing = {r.case.id: r.error or r.differences for r in results if r.outcome != "PASSED"}
    assert failing == {}


def test_a_changed_rule_value_fails_its_cases(monkeypatch: pytest.MonkeyPatch) -> None:
    """AC-R3: the employee's Social Insurance rate moved from 8.8% to 8.9% in the data."""
    real = payroll_rules.payroll_rows

    def changed() -> list[tuple[str, dict[str, Any]]]:
        found = real()
        for rule_id, values in found:
            if rule_id == "CY:PAY:2026":
                for c in values["parameters"]["contributions"]:
                    if (c["code"], c["payer"]) == ("SI", "EMPLOYEE"):
                        c["rate"] = "0.089"
        return found

    monkeypatch.setattr(payroll_rules, "payroll_rows", changed)
    failed = {r.case.id: r for r in run_all("CY.PAYROLL") if r.outcome == "FAILED"}
    assert "CY-PAY-2026-001" in failed
    assert failed["CY-PAY-2026-001"].differences["SI/EMPLOYEE"] == {"expected": "264.00",
                                                                    "got": "267.00"}  # fmt: skip


def case(**over: Any) -> Case:
    base: dict[str, Any] = {
        "id": "CY-TEST-001", "pack": "CY.VAT_CODES", "version": "CY:S19:open", "tag": "CURATOR",
        "title": "Synthetic case", "source": CaseSource(title="Synthetic source"),
        "inputs": {"code": "S19"}, "expected": {"rate": "0.19"},
    }  # fmt: skip
    return Case(**{**base, **over})


def test_a_case_says_where_it_comes_from() -> None:
    with pytest.raises(ValidationError, match="page or paragraph"):
        case(tag="OFFICIAL_EXAMPLE")
    with pytest.raises(ValidationError, match="only an official example"):
        case(known_disagreement="The rules say otherwise.")
    with pytest.raises(ValidationError):
        case(expected={})
    with pytest.raises(ValidationError):
        case(unknown="field")


def test_a_known_disagreement_is_reported_and_must_still_disagree() -> None:
    official = {"tag": "OFFICIAL_EXAMPLE", "known_disagreement": "Synthetic reason",
                "source": CaseSource(title="Synthetic guide", locator="p. 1")}  # fmt: skip
    differs = run(case(expected={"rate": "0.20"}, **official))
    assert (differs.outcome, differs.differences["rate"]) == (
        "KNOWN_DISAGREEMENT", {"expected": "0.20", "got": "0.19"})  # fmt: skip
    agrees = run(case(**official))
    assert agrees.outcome == "FAILED"
    assert "now agrees" in agrees.error


def test_a_case_that_cannot_run_is_an_error_not_a_pass() -> None:
    assert run(case(version="CY:NOPE:open")).outcome == "ERROR"
    assert run(case(pack="CY.NOTHING")).outcome == "ERROR"
    missing = run(case(pack="CY.PAYROLL", version="CY:PAY:1999", inputs={"income_tax_on": "1"}))
    assert (missing.outcome, "CY:PAY:1999" in missing.error) == ("ERROR", True)


def test_the_published_schema_is_current() -> None:
    assert json.loads(cases.SCHEMA.read_text("utf-8")) == schema()


def test_the_cases_screen_lists_results(books: dict[str, Any]) -> None:
    got = books["client"].get(f"{books['base']}/rules/cases")
    assert got.status_code == 200, got.content
    found = got.json()
    assert {c["pack"] for c in found} == PACKS
    one = next(c for c in found if c["id"] == "CY-PAY-2026-001")
    assert (one["outcome"], one["version"], one["tag"]) == ("PASSED", "CY:PAY:2026", "CURATOR")
    assert one["expected"]["paye"] == "164.63"
    summary = {v["version"]: v["cases"] for v in books["client"].get(
        f"{books['base']}/rules").json()["versions"]}  # fmt: skip
    assert summary["CY:PAY:2026"] == {"passed": 6, "failed": 0, "known": 0}
    assert summary["CY:R9:open"]["passed"] == 1
    assert Decimal(one["expected"]["net"]) == Decimal("2491.87")
