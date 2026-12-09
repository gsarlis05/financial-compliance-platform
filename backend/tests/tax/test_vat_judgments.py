"""Judgment records (M9-4, #317; AC-R5) on the golden quarter of ``test_vat_reports``: its exempt
purchase (200 on EX, 15 March) is a line the box rules cannot map, so it is an exception until an
approved judgment covers it. The judgment here is a fixture, not advice."""

import csv as csv_module
import io
from collections.abc import Callable
from typing import Any
from uuid import UUID

import pytest
from django.db import DatabaseError, IntegrityError, transaction
from openpyxl import load_workbook

from fcp.core.db.rls import set_context
from fcp.modules.audit_log.models import AuditEvent
from fcp.modules.tax.exports import judgment_lines
from fcp.modules.tax.models import VatJudgment, VatReport

from ..ledger.conftest import join
from .test_vat_reports import Q1, act, books, generate, scheme, v

pytestmark = pytest.mark.django_db
Make = Callable[..., Any]
__all__ = ["books", "v"]

JUDGMENT = {
    "question": "Where do the exempt purchases of March 2026 go?",
    "decision": "Box 7 only, as inputs without VAT",
    "rationale": "Fixture rationale: the purchases are inputs of the period and carry no VAT.",
    "sources": [{"title": "Fixture source", "locator": "para. 1"}],
    "category": "EXEMPT",
    "line_kind": "NET_PURCHASE",
    "applies_from": "2026-01-01",
    "outcome": "MAPPED",
    "boxes": ["7"],
    "uncertain": True,
}


def judge(v: dict[str, Any], client: Any = None, **body: Any) -> Any:
    return (client or v["client"]).post_json(f"{v['base']}/vat-judgments", {**JUDGMENT, **body})


def decide(v: dict[str, Any], judgment_id: str, what: str, client: Any = None,
           note: str = "") -> Any:  # fmt: skip
    return (client or v["client"]).post_json(
        f"{v['base']}/vat-judgments/{judgment_id}/{what}", {"note": note}
    )


def member(v: dict[str, Any], make_user: Make, api_client: Make, email: str, role: str) -> Any:
    return join(v["client"], v["ws"]["slug"], make_user(email), api_client, role)


def unsupported(report: dict[str, Any]) -> list[str]:
    return [e["detail"] for e in report["snapshot"]["exceptions"] if e["kind"] == "UNSUPPORTED"]


def box(report: dict[str, Any], name: str) -> str:
    return str(next(b["amount"] for b in report["final_return"]["boxes"] if b["box"] == name))


def test_an_unmapped_line_waits_for_an_approved_judgment(
    v: dict[str, Any], make_user: Make, api_client: Make
) -> None:
    scheme(v, 3, Q1)
    rid = generate(v).json()["id"]
    report = v["client"].get(f"{v['base']}/vat-reports/{rid}").json()
    assert len(unsupported(report)) == 1
    assert "Exempt" in unsupported(report)[0]
    assert box(report, "7") == "400.00"  # the S19 purchase only
    assert report["snapshot"]["return"]["judgments"] == []

    # Prepared, but not yet approved: still an exception.
    made = judge(v)
    assert made.status_code == 201, made.content
    j = made.json()
    assert (j["number"], j["status"], j["boxes"]) == ("J-1", "PROPOSED", ["7"])
    regenerated = act(v, rid, "regenerate").json()
    assert len(unsupported(regenerated)) == 1

    # The preparer cannot approve it; a reader cannot either; an accountant can.
    assert decide(v, j["id"], "approve").status_code == 403
    reader = member(v, make_user, api_client, "ro@example.test", "read_only")
    assert decide(v, j["id"], "approve", reader).status_code == 403
    accountant = member(v, make_user, api_client, "acc@example.test", "accountant")
    approved = decide(v, j["id"], "approve", accountant, "Agreed").json()
    assert (approved["status"], approved["self_approved"]) == ("APPROVED", False)

    # Now the line is mapped by the judgment, which the return pins and lists.
    report = act(v, rid, "regenerate").json()
    assert unsupported(report) == []
    assert box(report, "7") == "600.00"
    line = next(ln for ln in report["snapshot"]["lines"] if ln["category"] == "EXEMPT")
    assert line["mapping"] == "MAPPED"
    assert line["rule"] == "Judgment J-1 relied on: Box 7 only, as inputs without VAT"
    pinned = report["snapshot"]["return"]
    assert [x["number"] for x in pinned["judgments"]] == ["J-1"]
    assert pinned["uncertain"] is True
    assert report["final_return"]["judgments"][0]["number"] == "J-1"

    # Every export lists it, with the uncertain notice.
    set_context(tenant_id=UUID(v["ws"]["id"]))
    stored = VatReport.objects.get(id=rid)
    assert judgment_lines(stored, "en") == [
        "J-1: Where do the exempt purchases of March 2026 go? Decision: Box 7 only, as inputs "
        f"without VAT Approved on {approved['decided_at'][:10]}. Interpretation uncertain: "
        "professional review recommended."
    ]
    assert judgment_lines(stored, "el")[0].endswith(
        "Αβέβαιη ερμηνεία: συνιστάται επαγγελματικός έλεγχος."
    )
    url = f"{v['base']}/vat-reports/{rid}/export"
    book = load_workbook(io.BytesIO(v["client"].get(url, {"format": "xlsx"}).content))
    rows = list(book["Judgments"].iter_rows(values_only=True))
    assert (rows[1][0], rows[1][-1]) == ("J-1", "uncertain")
    summary = [r[0] for r in book["Summary"].iter_rows(values_only=True)]
    assert "Judgments relied on" in summary
    text = v["client"].get(url, {"format": "csv"}).content.decode()
    ex = next(r for r in csv_module.DictReader(io.StringIO(text)) if r["category"] == "EXEMPT")
    assert ex["rule"].startswith("Judgment J-1 relied on")
    assert v["client"].get(url, {"format": "pdf"}).status_code == 200

    set_context(tenant_id=UUID(v["ws"]["id"]))
    logged = AuditEvent.objects.filter(action__startswith="tax.judgment.").order_by("seq")
    events = [e.action for e in logged]
    assert events == ["tax.judgment.prepared", "tax.judgment.approved"]


def test_an_approved_judgment_never_changes(
    v: dict[str, Any], make_user: Make, api_client: Make
) -> None:
    accountant = member(v, make_user, api_client, "acc@example.test", "accountant")
    first = judge(v).json()
    decide(v, first["id"], "approve", accountant)
    set_context(tenant_id=UUID(v["ws"]["id"]))
    # As the runtime role: the database refuses a change of content, of status and a delete.
    with pytest.raises(DatabaseError, match="never changes"), transaction.atomic():
        VatJudgment.objects.filter(id=first["id"]).update(boxes=["6"])
    with pytest.raises(DatabaseError, match="never changes"), transaction.atomic():
        VatJudgment.objects.filter(id=first["id"]).update(status="REJECTED")
    with pytest.raises(DatabaseError, match="judgments are kept"), transaction.atomic():
        VatJudgment.objects.filter(id=first["id"]).delete()
    # Superseding it before a replacement is approved is refused too.
    with pytest.raises(DatabaseError, match="never changes"), transaction.atomic():
        VatJudgment.objects.filter(id=first["id"]).update(
            status="SUPERSEDED", superseded_at="2026-04-01T00:00Z"
        )

    # A change is a new judgment that supersedes it, once approved.
    second = judge(v, decision="Box 7, and Box 6 is not affected", supersedes=first["id"]).json()
    assert second["supersedes"] == "J-1"
    assert judge(v, supersedes=first["id"]).status_code == 409  # one replacement at a time
    decide(v, second["id"], "approve", accountant)
    listed = {j["number"]: j for j in v["client"].get(f"{v['base']}/vat-judgments").json()}
    assert listed["J-1"]["status"] == "SUPERSEDED"
    assert listed["J-1"]["superseded_by"] == "J-2"
    assert listed["J-2"]["status"] == "APPROVED"
    assert judge(v, supersedes=first["id"]).status_code == 422  # superseded: not in force

    scheme(v, 3, Q1)
    report = generate(v).json()
    assert [j["number"] for j in report["snapshot"]["return"]["judgments"]] == ["J-2"]


def test_preparer_rules_withdrawal_and_overlaps(
    v: dict[str, Any], make_user: Make, api_client: Make
) -> None:
    accountant = member(v, make_user, api_client, "acc@example.test", "accountant")
    # The preparer withdraws their own; a reason is needed.
    mine = judge(v).json()
    assert decide(v, mine["id"], "reject").status_code == 422
    withdrawn = decide(v, mine["id"], "reject", note="Wrong period").json()
    assert withdrawn["status"] == "REJECTED"
    assert decide(v, mine["id"], "approve", accountant).status_code == 409

    # In the database, the approver cannot be the preparer outside a one-person workspace.
    other = judge(v).json()
    set_context(tenant_id=UUID(v["ws"]["id"]))
    owner = VatJudgment.objects.get(id=other["id"]).created_by_id
    with pytest.raises((DatabaseError, IntegrityError)), transaction.atomic():
        VatJudgment.objects.filter(id=other["id"]).update(
            status="APPROVED", decided_by_id=owner, decided_at="2026-04-01T00:00Z"
        )
    # Marked self-approved does not help outside a one-person workspace.
    with pytest.raises(DatabaseError, match="cannot approve it"), transaction.atomic():
        VatJudgment.objects.filter(id=other["id"]).update(
            status="APPROVED",
            decided_by_id=owner,
            decided_at="2026-04-01T00:00Z",
            self_approved=True,
        )

    # Two approved judgments covering the same line: it stays an exception, never a choice.
    decide(v, other["id"], "approve", accountant)
    third = judge(v, boxes=["6", "7"], applies_to="2026-12-31").json()
    decide(v, third["id"], "approve", accountant)
    scheme(v, 3, Q1)
    report = generate(v).json()
    assert len(unsupported(report)) == 1
    assert "More than one judgment covers this line (J-2, J-3)" in unsupported(report)[0]

    # Validation: boxes, sources with locators, the window.
    assert judge(v, boxes=["5"]).status_code == 422
    assert judge(v, outcome="EXCLUDED").status_code == 422  # an exclusion has no boxes
    assert judge(v, sources=[{"title": "x", "locator": ""}]).status_code == 422
    assert judge(v, applies_to="2025-12-31").status_code == 422
    assert judge(v, category="NOT_A_CATEGORY").status_code == 422


def test_entries_and_window_limit_what_it_covers(v: dict[str, Any], make_user: Make,
                                                 api_client: Make) -> None:  # fmt: skip
    accountant = member(v, make_user, api_client, "acc@example.test", "accountant")
    scheme(v, 3, Q1)
    # Named entries that are not the exempt purchase, and a window that ends before it.
    for body in ({"entries": ["NOT-AN-ENTRY"]}, {"applies_to": "2026-03-14"}):
        j = judge(v, **body).json()
        decide(v, j["id"], "approve", accountant)
    report = generate(v).json()
    assert len(unsupported(report)) == 1
    assert report["snapshot"]["return"]["judgments"] == []


def test_one_person_self_approves_labelled(v: dict[str, Any]) -> None:
    slug = v["ws"]["slug"]
    assert v["client"].put_json(f"/api/w/{slug}/one-person", {"enabled": True}).status_code == 200
    j = judge(v, uncertain=False).json()
    approved = decide(v, j["id"], "approve").json()
    assert (approved["status"], approved["self_approved"]) == ("APPROVED", True)
    scheme(v, 3, Q1)
    rid = generate(v).json()["id"]
    set_context(tenant_id=UUID(v["ws"]["id"]))
    line = judgment_lines(VatReport.objects.get(id=rid), "en")[0]
    assert line.endswith(", self-approved (one-person workspace).")
    assert "uncertain" not in line
