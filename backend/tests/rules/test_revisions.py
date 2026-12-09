"""Rules revised since (M9-5, #318; AC-R6): a correction or a new rule version that covers the
period of a finalised return or a posted pay run flags it in the same request, with the change and
its source; the figures stay byte-identical. Synthetic data only."""

import json
from collections.abc import Callable
from datetime import date
from typing import Any

import pytest

from fcp.modules.rules.models import RuleVersion as Stored

from ..ledger.test_entries import act as entry_act
from ..payroll.test_runs import staff
from ..tax.test_vat_reports import Q1, act, books, generate, scheme, v
from ..tax.test_vat_workflow import boss

pytestmark = pytest.mark.django_db
Make = Callable[..., Any]
__all__ = ["books", "boss", "staff", "v"]


def finalised(v: dict[str, Any], boss: Any) -> dict[str, Any]:
    assert scheme(v, 3, Q1).status_code == 201
    rid = generate(v).json()["id"]
    assert act(v, rid, "review", boss).status_code == 200
    done: dict[str, Any] = act(v, rid, "finalise", boss).json()
    assert done["status"] == "FINALISED"
    assert done["revised_since"] == []
    return done


def figures(report: dict[str, Any]) -> bytes:
    return json.dumps([report["snapshot"], report["final_return"], report["snapshot_hash"]],
                      sort_keys=True).encode()  # fmt: skip


def new_version(pack: str, version: str, start: date, definition: dict[str, Any]) -> None:
    Stored.objects.create(
        id=f"{pack}/{version}", pack=pack, version=version, jurisdiction="CY",
        effective_from=start, content_hash="0" * 64, definition=definition, citations=[],
        review_subject="test",
    )  # fmt: skip


def test_a_correction_flags_a_finalised_return(v: dict[str, Any], boss: Any) -> None:
    done = finalised(v, boss)
    url = f"{v['base']}/vat-reports/{done['id']}"
    before = figures(v["client"].get(url).json())

    # A correction from after the period started does not apply to this return: no flag.
    later = v["client"].post_json(f"{v['base']}/vat-box-rules/corrections", {
        "effective_from": "2026-02-01", "category": "IMPORT", "line": "NET_PURCHASE",
        "status": "MAPPED", "boxes": ["7"], "source": "Demo adviser's note"})  # fmt: skip
    assert later.status_code == 201, later.content
    assert v["client"].get(url).json()["revised_since"] == []

    # One that covers it flags it in the same request; the figures do not move.
    made = v["client"].post_json(f"{v['base']}/vat-box-rules/corrections", {
        "effective_from": "2026-01-01", "category": "EXEMPT", "line": "NET_PURCHASE",
        "status": "MAPPED", "boxes": ["7"], "source": "Demo adviser's note"})  # fmt: skip
    assert made.status_code == 201, made.content
    after = v["client"].get(url).json()
    assert figures(after) == before
    [flag] = after["revised_since"]
    assert (flag["subject"], flag["change"], flag["source"]) == (
        "VAT_RETURN",
        "CORRECTION",
        "Demo adviser's note",
    )
    assert flag["what"] == "Box rule EXEMPT|NET_PURCHASE: boxes 7, status MAPPED"
    assert flag["label"] == "VAT return 01/01/2026 to 31/03/2026, version 1"

    # A VAT code's name changes no figure; its rate does, for a code the return used.
    name = v["client"].post_json(f"{v['base']}/vat-codes/S19/corrections", {
        "effective_from": "2026-01-01", "name": "Standard rate, renamed (Demo)",
        "source": "Demo"})  # fmt: skip
    assert name.status_code == 201, name.content
    assert len(v["client"].get(url).json()["revised_since"]) == 1
    rate = v["client"].post_json(f"{v['base']}/vat-codes/S19/corrections", {
        "effective_from": "2026-03-01", "rate": "0.20",
        "source": "Demo notice"})  # fmt: skip
    assert rate.status_code == 201, rate.content
    flags = v["client"].get(url).json()["revised_since"]
    assert [f["what"] for f in flags][-1] == "VAT code S19: rate 0.2000"

    # The Rules screen lists them.
    listed = v["client"].get(f"{v['base']}/rules/revisions").json()
    assert [(f["subject_id"], f["change"]) for f in listed] == [
        (done["id"], "CORRECTION"), (done["id"], "CORRECTION")]  # fmt: skip
    assert figures(v["client"].get(url).json()) == before


def test_a_new_version_flags_returns_and_drafts_are_not_flagged(
    v: dict[str, Any], boss: Any
) -> None:
    done = finalised(v, boss)
    url = f"{v['base']}/vat-reports/{done['id']}"
    # A new box rules version covering the period, and a new S19 version with another rate.
    new_version("CY.VAT_BOXES", "CY-VAT-BOXES@2", date(2026, 3, 1), {"boxes": []})
    new_version("CY.VAT_CODES", "CY:S19:2026-03", date(2026, 3, 1),
                {"code": "S19", "rate": "0.2000", "treatment": "STANDARD"})  # fmt: skip
    # A version of a code the return did not use, and one starting after the period.
    new_version("CY.VAT_CODES", "CY:R3:2026-03", date(2026, 3, 1),
                {"code": "R3", "rate": "0.0400", "treatment": "REDUCED"})  # fmt: skip
    new_version("CY.VAT_BOXES", "CY-VAT-BOXES@3", date(2026, 4, 1), {"boxes": []})
    flags = v["client"].get(url).json()["revised_since"]
    assert sorted(f["what"] for f in flags) == [
        "Box rules CY-VAT-BOXES@2 (the return used CY-VAT-BOXES@1)",
        "VAT code S19: CY:S19:2026-03, rate 0.2000, STANDARD",
    ]
    assert {f["source"] for f in flags} == {"No source recorded"}

    # A draft is not flagged: it is regenerated with the rules in force.
    assert scheme(v, 3, "2026-04-01").status_code in (201, 422)
    draft = generate(v, "2026-04-01").json()
    assert v["client"].get(f"{v['base']}/vat-reports/{draft['id']}").json()[
        "revised_since"] == []  # fmt: skip


def test_a_new_payroll_version_flags_a_posted_run(staff: dict[str, Any]) -> None:
    c, base = staff["client"], staff["base"]
    run = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01"}).json()
    url = f"{base}/payroll/runs/{run['id']}"
    new_version("CY.PAYROLL", "CY:PAY:2026-B", date(2026, 1, 1), {"parameters": {}})
    assert c.get(url).json()["revised_since"] == []  # a draft entry: not posted yet
    assert entry_act(staff, run["entry_id"], "post").status_code == 200
    before = c.get(url).json()
    [flag] = before.pop("revised_since")
    assert (flag["subject"], flag["change"], flag["label"]) == (
        "PAY_RUN",
        "NEW_VERSION",
        "Pay run 01/2026",
    )
    assert flag["what"] == "Payroll rules CY:PAY:2026-B from 01/01/2026 (the run used CY:PAY:2026)"
    # One for another year does not cover January.
    new_version("CY.PAYROLL", "CY:PAY:2027", date(2027, 1, 1), {"parameters": {}})
    after = c.get(url).json()
    assert len(after.pop("revised_since")) == 1
    assert after == before  # the run's figures never change
    listed = c.get(f"{base}/rules/revisions").json()
    assert [f["subject"] for f in listed] == ["PAY_RUN"]
