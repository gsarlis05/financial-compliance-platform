"""The tax calendar fed from computations (M9-6, #319; AC-R7): one item per due date per
computation, generated again without change; the source of each due-date rule, or the reason the
date is not known; paid when the matching payment is posted; manual items stay; reminders through
the alerts, with no amounts. Synthetic data only."""

from datetime import UTC, date, datetime
from decimal import Decimal
from types import SimpleNamespace
from typing import Any

import pytest
from django.core.management import call_command

from fcp.core.errors import NotFoundError
from fcp.modules.dashboards.models import Alert, AlertEmail
from fcp.modules.projections import calendar as cit_calendar
from fcp.modules.taxrules import due_dates
from fcp.modules.taxrules.api import DueRule, Unknown, due_rule

from ..ledger.conftest import join
from ..ledger.test_entries import act as entry_act
from ..payroll.test_runs import staff
from ..tax.test_vat_reports import Q1, act, books, generate, post, scheme, v
from ..tax.test_vat_workflow import boss

pytestmark = pytest.mark.django_db
__all__ = ["books", "boss", "staff", "v"]
SETTLE = "CY:SETTLE:open"
SOURCE = {"publisher": "Demo publisher", "title": "Demo guide", "url": "https://example.test/g",
          "locator": "page 3"}  # fmt: skip


def synthetic(*rules: dict[str, Any]) -> dict[str, Any]:
    left = {r["obligation"] for r in rules}
    return {"jurisdiction": "CY", "rules": list(rules),
            "unknown": [{"obligation": o, "reason": "Demo: not known"}
                        for o in due_dates.OBLIGATIONS if o not in left]}  # fmt: skip


def rule(obligation: str, months: int = 2, day: int | str = 10, **more: Any) -> dict[str, Any]:
    return {"id": f"CY:DUE:{obligation}:demo", "obligation": obligation,
            "effective_from": "2020-01-01", "months_after": months, "day": day,
            "sources": [SOURCE], **more}  # fmt: skip


def calendar(c: Any, base: str, today: str = "2026-05-01") -> dict[str, Any]:
    found = c.get(f"{base}/tax-calendar?today={today}")
    assert found.status_code == 200, found.content
    out: dict[str, Any] = found.json()
    return out


def test_due_date_rules_are_sourced_data() -> None:
    # The data file enters no VAT or payroll rule: no source could be read, so each says why.
    for o in due_dates.OBLIGATIONS:
        found = due_rule("CY", o, date(2026, 3, 31))
        assert isinstance(found, Unknown)
        assert "No readable source" in found.reason
    assert "No due-date rule for GR" in str(due_rule("GR", "VAT_RETURN", date(2026, 3, 31)))
    rules, _ = due_dates.parse(synthetic(rule("VAT_RETURN"), rule("PAYROLL_SI", 1, "LAST")))
    vat, si = rules
    assert vat.due(date(2026, 3, 31)) == date(2026, 5, 10)
    assert vat.due(date(2026, 12, 31)) == date(2027, 2, 10)
    assert si.due(date(2026, 1, 31)) == date(2026, 2, 28)
    assert rule_hash_is_stable(vat)
    # A rule without a URL and a locator is not entered; overlaps and silent gaps are refused.
    for bad, message in (
        (synthetic({**rule("VAT_RETURN"), "sources": [{**SOURCE, "locator": ""}]}), "locator"),
        (synthetic(rule("VAT_RETURN"), {**rule("VAT_RETURN"), "id": "CY:DUE:2"}), "overlap"),
        ({"jurisdiction": "CY", "rules": [], "unknown": []}, "neither a rule nor a reason"),
        (synthetic(rule("VAT_RETURN", day=32)), "1 to 31"),
        (synthetic(rule("VAT_RETURN", months=25)), "0 to 24"),
        (synthetic({**rule("VAT_RETURN"), "obligation": "OTHER"}), "unknown obligation"),
    ):
        with pytest.raises(ValueError, match=message):
            due_dates.parse(bad)
    assert due_dates.due_date_versions() == []  # nothing entered: nothing in the registry


def rule_hash_is_stable(r: DueRule) -> bool:
    return r.content_hash == due_dates.parse(synthetic(rule("VAT_RETURN")))[0][0].content_hash


def finalised(v: dict[str, Any], boss: Any) -> str:
    assert scheme(v, 3, Q1).status_code == 201
    rid: str = generate(v).json()["id"]
    assert act(v, rid, "review", boss).status_code == 200
    assert act(v, rid, "finalise", boss).json()["status"] == "FINALISED"
    return rid


def by_key(cal: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["key"]: i for i in cal["items"]}


def test_vat_items_from_returns(v: dict[str, Any], boss: Any, monkeypatch: Any) -> None:
    c, base = v["client"], v["base"]
    rid = finalised(v, boss)
    cal = calendar(c, base)
    items = by_key(cal)
    ret, pay = items["VAT_RETURN:2026-01-01"], items["VAT_PAYMENT:2026-01-01"]
    # The date is not known: no sourced rule, nothing entered; the reason is given.
    assert (ret["basis"], ret["due_date"], ret["amount"], ret["status"]) == (
        "UNKNOWN", None, None, "OPEN")  # fmt: skip
    assert "No readable source" in ret["unknown_reason"]
    assert (pay["amount"], pay["status"], pay["subject_id"]) == ("140.00", "OPEN", rid)
    assert pay["subject_label"] == "VAT return 01/01/2026 to 31/03/2026, version 1"
    # The Greek screen has every text in Greek.
    assert (pay["label_el"], pay["subject_label_el"]) == (
        "Πληρωμή ΦΠΑ, 01/01/2026 έως 31/03/2026",
        "Δήλωση ΦΠΑ 01/01/2026 έως 31/03/2026, έκδοση 1")  # fmt: skip
    assert ret["unknown_reason_el"].startswith("Δεν υπάρχει ακόμη πηγή")
    # The current quarter is not yet prepared: listed so it is not missed.
    assert items["VAT_RETURN:2026-04-01"]["notes"] == ["Not yet prepared."]
    assert items["VAT_RETURN:2026-04-01"]["notes_el"] == ["Δεν έχει ακόμη ετοιμαστεί."]
    assert calendar(c, base) == cal  # generated again: the same items (idempotent)

    # The date the owner entered is used, labelled as entered.
    assert c.put_json(f"{base}/vat-reports/{rid}/due-date",
                      {"due_date": "2026-05-11"}).status_code == 200  # fmt: skip
    pay = by_key(calendar(c, base))["VAT_PAYMENT:2026-01-01"]
    assert (pay["basis"], pay["due_date"]) == ("ENTERED", "2026-05-11")

    # A sourced rule wins, and the item carries its source and hash.
    monkeypatch.setattr(due_dates, "_data", lambda: {"CY": due_dates.parse(synthetic(
        rule("VAT_RETURN"), rule("VAT_PAYMENT")))})  # fmt: skip
    pay = by_key(calendar(c, base))["VAT_PAYMENT:2026-01-01"]
    assert (pay["basis"], pay["due_date"]) == ("RULE", "2026-05-10")
    assert pay["rule"]["id"] == "CY:DUE:VAT_PAYMENT:demo"
    assert pay["rule"]["sources"] == [SOURCE]

    # A payment of another amount does not match; the right one does; a reversed one does not.
    post(v, "2026-04-20", ("2120", "100", "0", SETTLE), ("1300", "0", "100", None))
    assert by_key(calendar(c, base))["VAT_PAYMENT:2026-01-01"]["status"] == "OPEN"
    wrong = post(v, "2026-04-25", ("2120", "140", "0", SETTLE), ("1300", "0", "140", None))
    assert by_key(calendar(c, base))["VAT_PAYMENT:2026-01-01"]["status"] == "PAID"
    why = {"reason": "Demo: entered in error", "reversal_date": "2026-04-26"}
    undone = entry_act(v, wrong, "reverse", body=why)
    assert undone.status_code == 201, undone.content
    assert entry_act(v, undone.json()["id"], "post").status_code == 200
    assert by_key(calendar(c, base))["VAT_PAYMENT:2026-01-01"]["status"] == "OPEN"
    post(v, "2026-05-05", ("2120", "140", "0", SETTLE), ("1300", "0", "140", None))
    pay = by_key(calendar(c, base, "2026-05-06"))["VAT_PAYMENT:2026-01-01"]
    assert (pay["status"], pay["done_on"]) == ("PAID", "2026-05-05")
    assert pay["payment_ref"]

    # Filing marks the return done.
    filed = act(v, rid, "filed", boss, filed_on="2026-05-04", reference="TFA-DEMO-1",
                evidence="Demo acknowledgement")  # fmt: skip
    assert filed.status_code == 200, filed.content
    ret = by_key(calendar(c, base, "2026-05-06"))["VAT_RETURN:2026-01-01"]
    assert (ret["status"], ret["done_on"]) == ("DONE", "2026-05-04")


def test_payroll_items_from_posted_runs(staff: dict[str, Any], make_user: Any,
                                        api_client: Any) -> None:  # fmt: skip
    c, base = staff["client"], staff["base"]
    run = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01"}).json()
    assert [i for i in calendar(c, base)["items"] if i["subject_type"] == "pay_run"] == []
    assert entry_act(staff, run["entry_id"], "post").status_code == 200
    items = by_key(calendar(c, base))
    si, paye = items[f"PAYROLL_SI:{run['id']}"], items[f"PAYROLL_PAYE:{run['id']}"]
    assert (paye["amount"], paye["status"], paye["basis"]) == ("164.63", "OPEN", "UNKNOWN")
    assert si["label"] == "Contributions of pay run 01/2026"
    assert (si["label_el"], si["subject_label_el"], si["notes_el"]) == (
        "Εισφορές της μισθοδοσίας 01/2026", "Μισθοδοσία 01/2026",
        ["Καλύπτει 01/01/2026 έως 31/01/2026."])  # fmt: skip
    assert paye["unknown_reason_el"]
    assert si["amount"] is not None
    assert si["status"] == "OPEN"
    # Who may not read payroll does not see its items.
    viewer = join(c, staff["ws"]["slug"], make_user("ro@example.test"), api_client, "read_only")
    assert not [i for i in calendar(viewer, base)["items"] if i["subject_type"] == "pay_run"]
    made = c.post_json(
        f"{base}/payroll/runs/{run['id']}/payments",
        {"kind": "PAYE", "bank_account_id": staff["bank"]["id"], "paid_on": "2026-02-10"},
    )
    assert made.status_code in (200, 201), made.content
    payment = next(p for p in made.json()["payments"] if p["kind"] == "PAYE")
    assert by_key(calendar(c, base))[f"PAYROLL_PAYE:{run['id']}"]["status"] == "OPEN"  # a draft
    assert entry_act(staff, payment["entry_id"], "post").status_code == 200
    paye = by_key(calendar(c, base))[f"PAYROLL_PAYE:{run['id']}"]
    assert (paye["status"], paye["done_on"]) == ("PAID", "2026-02-10")


def test_corporate_tax_items_and_manual_items(v: dict[str, Any]) -> None:
    c, base = v["client"], v["base"]
    items = by_key(calendar(c, base, "2026-05-01"))
    first = items["CIT_INSTALMENT:2026:1"]
    assert (first["due_date"], first["basis"], first["rule"]["id"]) == (
        "2026-07-31", "RULE", "CY:CIT:2026")  # fmt: skip
    assert first["rule"]["sources"]
    assert first["amount"] is None
    assert items["CIT_INSTALMENT:2026:2"]["due_date"] == "2026-12-31"
    assert items["CIT_FINAL:2026:0"]["due_date"] == "2027-08-01"
    assert items["CIT_FINAL:2025:0"]["rule"]["id"] == "CY:CIT:2020"
    # A manual tax payment stays as it is and, marked paid, pays the instalment of its date.
    manual = c.post_json(f"{base}/tax-payments", {
        "kind": "CORPORATE_TAX", "period_label": "2026 instalment 1", "due_date": "2026-07-31",
        "amount": "1000.00", "nature": "COMMITTED", "paid_on": "2026-07-30",
        "reference": "Demo receipt"})  # fmt: skip
    assert manual.status_code == 201, manual.content
    cal = calendar(c, base, "2026-08-01")
    assert [m["period_label"] for m in cal["manual"]] == ["2026 instalment 1"]
    first = by_key(cal)["CIT_INSTALMENT:2026:1"]
    assert (first["status"], first["done_on"], first["payment_ref"]) == (
        "PAID", "2026-07-30", "Demo receipt")  # fmt: skip


def test_reminders_reuse_the_alerts_without_amounts(v: dict[str, Any], boss: Any) -> None:
    c, base = v["client"], v["base"]
    rid = finalised(v, boss)
    assert c.put_json(f"{base}/vat-reports/{rid}/due-date",
                      {"due_date": "2026-05-11"}).status_code == 200  # fmt: skip
    pref = c.put_json(f"/api/w/{v['ws']['slug']}/alert-email-preference",
                      {"mode": "IMMEDIATE", "language": "en"})  # fmt: skip
    assert pref.status_code == 200, pref.content
    url = f"{base}/alerts/check-tax-due"
    early = c.post_json(url, {"today": "2026-04-01"})
    assert early.status_code == 200, early.content
    soon = c.post_json(url, {"today": "2026-05-05"})
    assert soon.status_code == 200, soon.content
    assert c.post_json(url, {"today": "2026-05-06"}).json()["raised"] == 0  # same state
    titles = list(Alert.objects.filter(kind="TAX_DUE", period=date(2026, 5, 11))
                  .order_by("created_at").values_list("title", "severity"))  # fmt: skip
    assert ("VAT payment, 01/01/2026 to 31/03/2026: due on 11/05/2026", "WARNING") in titles
    c.post_json(url, {"today": "2026-05-12"})
    overdue = Alert.objects.get(kind="TAX_DUE", state="OVERDUE",
                                title__startswith="VAT payment")  # fmt: skip
    assert (overdue.title, overdue.severity) == (
        "VAT payment, 01/01/2026 to 31/03/2026: overdue since 11/05/2026",
        "CRITICAL",
    )
    assert "140" not in overdue.title + overdue.detail
    emails = list(AlertEmail.objects.all())
    assert emails
    assert all("140" not in e.subject + e.body for e in emails)
    # Paid: settled, no more alerts.
    post(v, "2026-05-13", ("2120", "140", "0", SETTLE), ("1300", "0", "140", None))
    assert c.post_json(url, {"today": "2026-05-14"}).json()["raised"] == 0
    listed = c.get(f"{base}/alerts").json()
    assert any(a["kind"] == "TAX_DUE" for a in listed)


def test_corporate_tax_amount_from_the_projection_and_no_rules(
    v: dict[str, Any], monkeypatch: Any
) -> None:
    """The amount is the tax paid in the month by the projection covering it; a year without a
    corporate tax rule set has no items (the projection itself is stubbed: synthetic)."""
    c, base = v["client"], v["base"]
    run = SimpleNamespace(id="00000000-0000-0000-0000-000000000001",
                          created_at=datetime(2026, 4, 30, 9, 0, tzinfo=UTC))  # fmt: skip
    monkeypatch.setattr(cit_calendar, "covering", lambda *_: run)
    paid = {"CF.TAX_PAID": {date(2026, 7, 1): Decimal("-500.00")}}
    monkeypatch.setattr(cit_calendar, "forecast_values", lambda _run: paid)
    items = by_key(calendar(c, base, "2026-05-01"))
    first = items["CIT_INSTALMENT:2026:1"]
    assert (first["amount"], first["subject_type"], first["subject_label"]) == (
        "500.00", "projection", "Projection of 30/04/2026")  # fmt: skip
    assert first["notes"] == ["Mark the payment paid under tax payments entered by hand."]
    assert (first["label_el"], first["subject_label_el"]) == (
        "Εταιρικός φόρος 2026, προσωρινή δόση 1", "Προβολή της 30/04/2026")  # fmt: skip
    assert len(first["notes_el"]) == 1
    second = items["CIT_INSTALMENT:2026:2"]
    assert second["amount"] is None  # no tax paid that month
    assert second["notes"][0] == "The projection has no tax payment in this month."

    def no_rules(*_: Any, **__: Any) -> Any:
        raise NotFoundError("Demo: no corporate tax rules")

    monkeypatch.setattr(cit_calendar, "rules_for", no_rules)
    left = calendar(c, base, "2026-05-01")["items"]
    assert not [i for i in left if i["obligation"].startswith("CIT_")]


def test_the_rule_cases_command(capsys: Any) -> None:
    call_command("run_rule_cases")
    out = capsys.readouterr().out
    assert "PASSED" in out
    assert out.rstrip().endswith("rule cases, all as expected.")
