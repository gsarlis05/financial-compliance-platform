"""The rule registry, the source library and professional verifications (M9-1, #314; AC-R1,
AC-R2). Synthetic people and figures; the professional below is invented for the test."""

import time
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import pytest
from django.conf import settings
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from fcp.core.db.rls import set_context
from fcp.modules.audit_log.models import AuditEvent
from fcp.modules.identity import oidc
from fcp.modules.rules import registry
from fcp.modules.rules.api import RuleVersion, RuleVersionChangedError, matches, rules_hash, sync
from fcp.modules.rules.models import ProfessionalVerification
from fcp.modules.rules.models import RuleVersion as Stored
from fcp.modules.taxrules.api import rules_for

from ..ledger.conftest import books, join
from ..payroll.test_runs import staff
from ..tax.test_vat_reports import generate, scheme

pytestmark = pytest.mark.django_db
__all__ = ["books", "staff"]
PACKS = {"CY.VAT_CODES", "CY.VAT_BOXES", "CY.CORPORATE_INCOME_TAX", "CY.PAYROLL"}


def get(books: dict[str, Any], path: str = "") -> Any:
    return books["client"].get(f"{books['base']}/rules{path}")


def by_id(found: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {f"{v['pack']}/{v['version']}": v for v in found["versions"]}


def test_every_rule_set_in_use_is_registered_with_its_hash(books: dict[str, Any]) -> None:
    got = get(books)
    assert got.status_code == 200, got.content
    found = got.json()
    versions = by_id(found)
    assert {v["pack"] for v in found["versions"]} == PACKS
    for key in ("CY.CORPORATE_INCOME_TAX/CY:CIT:2026", "CY.PAYROLL/CY:PAY:2026",
                "CY.VAT_BOXES/CY-VAT-BOXES@1", "CY.VAT_CODES/CY:S19:open"):  # fmt: skip
        v = versions[key]
        assert v["content_hash"] == Stored.objects.get(id=key).content_hash
        assert len(v["content_hash"]) == 64
        assert v["review_status"] in ("PENDING", "OWNER_CHECKED")  # nobody has verified them
        # Screens word the status themselves, in English or Greek, from its date and checker.
        assert (v["review_on"] is None) == (v["review_status"] == "PENDING")
        assert v["verified_here"] is False
    # Each stored hash is the hash of the stored definition.
    for row in Stored.objects.all():
        assert row.content_hash == rules_hash(row.definition)
    pay = versions["CY.PAYROLL/CY:PAY:2026"]
    assert pay["effective_from"] == "2026-01-01"
    assert pay["pack_title"] == "Payroll contributions and PAYE"


def test_gaps_are_shown_never_filled_in(books: dict[str, Any]) -> None:
    found = get(books).json()
    versions = by_id(found)
    # The VAT code catalogue cites no source yet; the corporate tax sets cite no locators.
    assert versions["CY.VAT_CODES/CY:S19:open"]["gaps"] == ["NO_SOURCE"]
    assert versions["CY.CORPORATE_INCOME_TAX/CY:CIT:2026"]["gaps"] == ["NO_LOCATOR"]
    # Nobody has recorded retrieving a source, so every source says so.
    assert found["sources"]
    assert all("NO_RETRIEVAL_DATE" in s["gaps"] for s in found["sources"])
    assert all(s["retrieved_on"] is None and s["document_sha256"] == "" for s in found["sources"])
    # A document cited by several versions is one source in the library.
    ey = [s for s in found["sources"] if "taxnews.ey.com" in s["url"]]
    assert len(ey) == 1
    assert set(ey[0]["cited_by"]) >= {"CY.CORPORATE_INCOME_TAX/CY:CIT:2020",
                                      "CY.CORPORATE_INCOME_TAX/CY:CIT:2026"}  # fmt: skip


def test_computations_pin_the_registered_hash(staff: dict[str, Any]) -> None:
    """AC-R1: what a pay run, a VAT return and a corporate tax run pinned is the registry entry."""
    c, base = staff["client"], staff["base"]
    run = c.post_json(f"{base}/payroll/runs", {"month": "2026-01-01"})
    assert run.status_code == 201, run.content
    set_context(tenant_id=UUID(staff["ws"]["id"]))
    from fcp.modules.payroll.models import PayRun  # noqa: PLC0415

    pinned = PayRun.objects.get(id=run.json()["id"]).rules
    assert pinned["hash"] == Stored.objects.get(id="CY.PAYROLL/CY:PAY:2026").content_hash
    cit = rules_for("CY", date(2026, 1, 1)).as_refs()
    assert cit["hash"] == Stored.objects.get(id="CY.CORPORATE_INCOME_TAX/CY:CIT:2026").content_hash
    assert matches(
        "CY.CORPORATE_INCOME_TAX",
        "CY:CIT:2026",
        Stored.objects.get(id="CY.CORPORATE_INCOME_TAX/CY:CIT:2026").definition,
    )
    assert not matches("CY.CORPORATE_INCOME_TAX", "CY:CIT:2026", {"rate": "0.99"})

    assert scheme(staff, 3, "2026-01-01").status_code == 201
    vat = generate(staff).json()
    assert vat["snapshot"]["return"]["rules_hash"] == Stored.objects.get(
        id="CY.VAT_BOXES/CY-VAT-BOXES@1").content_hash  # fmt: skip


def test_sync_is_idempotent_and_refuses_a_changed_definition(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    before = {r.id: r.content_hash for r in Stored.objects.all()}
    assert sync() == len(before)
    assert {r.id: r.content_hash for r in Stored.objects.all()} == before

    real = registry._PROVIDERS["PAYROLL"]

    def changed() -> list[RuleVersion]:
        found = list(real())
        first = found[0]
        found[0] = RuleVersion(kind=first.kind, version=first.version,
                               jurisdiction=first.jurisdiction,
                               effective_from=first.effective_from,
                               effective_to=first.effective_to,
                               definition={**first.definition, "changed": "yes"},
                               review_subject=first.review_subject)  # fmt: skip
        return found

    monkeypatch.setitem(registry._PROVIDERS, "PAYROLL", changed)
    with pytest.raises(RuleVersionChangedError, match="Register the change as a new version"):
        sync()
    assert {r.id: r.content_hash for r in Stored.objects.all()} == before


def test_a_definition_holds_no_floats() -> None:
    with pytest.raises(TypeError):
        rules_hash({"rate": 0.19})
    assert rules_hash({"b": "1", "a": [date(2026, 1, 1)]}) == rules_hash({"a": ["2026-01-01"],
                                                                          "b": "1"})  # fmt: skip


@pytest.mark.parametrize("table", ["rules_source", "rules_version"])
def test_the_registry_is_read_only_for_the_runtime_role(table: str) -> None:
    """AC-R2."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT privilege_type FROM information_schema.role_table_grants "
            "WHERE table_name = %s AND grantee = %s",
            [table, settings.DB_APP_ROLE_NAME],
        )
        assert {row[0] for row in cursor.fetchall()} == {"SELECT"}


def test_verifications_are_append_only_for_the_runtime_role() -> None:
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT privilege_type FROM information_schema.role_table_grants "
            "WHERE table_name = 'rules_professional_verification' AND grantee = %s",
            [settings.DB_APP_ROLE_NAME],
        )
        assert {row[0] for row in cursor.fetchall()} == {"SELECT", "INSERT"}


def verification(**extra: Any) -> dict[str, Any]:
    return {"pack": "CY.PAYROLL", "versions": ["CY:PAY:2026"], "professional": "Demo Adviser",
            "qualification": "Synthetic register no. 0000", "verified_on": "2026-12-01",
            "scope": "Contribution rates, ceilings and PAYE bands for 2026", **extra}  # fmt: skip


def test_a_professional_verification_applies_to_this_workspace_only(
    books: dict[str, Any], make_user: Any, api_client: Any, make_workspace: Any
) -> None:
    made = books["client"].post_json(f"{books['base']}/rules/verifications", verification())
    assert made.status_code == 201, made.content
    assert made.json()["recorded_by"] == books["owner"].email
    versions = by_id(get(books).json())
    pay = versions["CY.PAYROLL/CY:PAY:2026"]
    assert (pay["review_status"], pay["verified_here"]) == ("PROFESSIONALLY_VERIFIED", True)
    assert "Demo Adviser" in pay["review_note"]
    assert (pay["review_on"], pay["review_by"]) == (
        "2026-12-01",
        "Demo Adviser (Synthetic register no. 0000)",
    )
    # Versions it does not name are not verified by it.
    assert versions["CY.PAYROLL/CY:PAY:2025"]["verified_here"] is False
    event = AuditEvent.objects.get(action="rules.verification.recorded")
    assert (event.changes["pack"], event.changes["versions"]) == ("CY.PAYROLL", "CY:PAY:2026")

    # Another workspace does not see it, in the registry or the history.
    other_owner = make_user()
    ws = make_workspace(other_owner, name="Other")
    other = api_client(other_owner)
    entity = other.get(f"/api/w/{ws['slug']}/entities").json()[0]
    theirs = other.get(f"/api/w/{ws['slug']}/entities/{entity['id']}/rules").json()
    assert by_id(theirs)["CY.PAYROLL/CY:PAY:2026"]["verified_here"] is False
    assert other.get(f"/api/w/{ws['slug']}/entities/{entity['id']}/rules/verifications"
                     ).json() == []  # fmt: skip

    # A withdrawal is a new record; the history keeps both.
    withdraw = verification(outcome="WITHDRAWN", versions=[])
    withdrawn = books["client"].post_json(f"{books['base']}/rules/verifications", withdraw)
    assert withdrawn.status_code == 201, withdrawn.content
    assert by_id(get(books).json())["CY.PAYROLL/CY:PAY:2026"]["verified_here"] is False
    assert [r["outcome"] for r in get(books, "/verifications").json()] == ["WITHDRAWN",
                                                                           "VERIFIED"]  # fmt: skip
    set_context(tenant_id=UUID(books["ws"]["id"]))
    assert ProfessionalVerification.objects.count() == 2


def test_recording_a_verification_is_checked(
    books: dict[str, Any], make_user: Any, api_client: Any
) -> None:
    url = f"{books['base']}/rules/verifications"
    c = books["client"]
    bad = c.post_json(url, verification(versions=["CY:PAY:1999"]))
    assert bad.status_code == 422
    assert "versions" in bad.json()["errors"]
    assert c.post_json(url, verification(versions=[])).status_code == 422
    assert c.post_json(url, verification(pack="CY.NOTHING")).status_code == 404
    future = (timezone.localdate() + timedelta(days=2)).isoformat()
    assert c.post_json(url, verification(verified_on=future)).status_code == 422
    assert c.post_json(url, verification(professional="")).status_code == 422
    # An accountant may read the registry but not record a verification.
    accountant = join(c, books["ws"]["slug"], make_user(), api_client, "accountant")
    assert accountant.get(f"{books['base']}/rules").status_code == 200
    assert accountant.post_json(url, verification()).status_code == 403
    # Recording one needs a recent sign-in.
    session = c.session
    session[oidc.SESSION_AUTH_TIME] = int(time.time()) - 600
    session.save()
    assert c.post_json(url, verification()).json()["code"] == "auth.step_up_required"


def test_the_database_keeps_verifications(books: dict[str, Any]) -> None:
    made = books["client"].post_json(f"{books['base']}/rules/verifications", verification())
    assert made.status_code == 201, made.content
    set_context(tenant_id=UUID(books["ws"]["id"]))
    for change in (
        lambda: ProfessionalVerification.objects.filter(id=made.json()["id"]).update(scope="x"),
        lambda: ProfessionalVerification.objects.filter(id=made.json()["id"]).delete(),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()
