"""Public interface of the ``rules`` module and its HTTP routes (M9-1, #314; brief 28).

The registry of every rule version with its content hash, sources and review status, the source
library with its gaps, and the workspace's record of professional verifications. Modules that own
rules register them here (``register_rules``); this module imports none of them.
"""

from datetime import date, datetime
from typing import Any, Literal
from uuid import UUID

from django.http import HttpRequest
from ninja import Field, Router, Schema, Status

from fcp.core.api.permissions import requires
from fcp.modules.identity.api import require_recent_auth
from fcp.modules.tenancy.api import workspace_ctx

from . import services
from .cases import Result, register_case_runner, register_cases, run_all
from .models import ProfessionalVerification
from .registry import Citation as RuleCitation
from .registry import RuleVersionChangedError, matches, sync
from .registry import Version as RuleVersion
from .registry import content_hash as rules_hash
from .registry import register as register_rules
from .revisions import NewVersion as NewRuleVersion
from .revisions import RevisionFlag, flags, register_revision_check, versions_since

__all__ = [
    "NewRuleVersion",
    "RevisionFlag",
    "RuleCitation",
    "RuleRevisionOut",
    "RuleVersion",
    "RuleVersionChangedError",
    "matches",
    "register_case_runner",
    "register_cases",
    "register_revision_check",
    "register_rules",
    "revision_out",
    "router",
    "rules_hash",
    "sync",
    "versions_since",
]

router = Router(tags=["rules"])
BASE = "/w/{slug}/entities/{uuid:entity_id}/rules"


class RuleCitationOut(Schema):
    source: str = Field(description="The source's id in the library")
    title: str
    locator: str = Field(description="Article, section, page or paragraph; blank is a gap")
    note: str


class RuleCaseCount(Schema):
    passed: int
    failed: int = Field(description="Failed or could not run")
    known: int = Field(description="Official examples the rules knowingly do not reproduce")


class RuleVersionOut(Schema):
    pack: str
    pack_title: str
    pack_title_el: str
    version: str
    effective_from: date | None
    effective_to: date | None
    content_hash: str = Field(description="SHA-256 of the definition's canonical JSON")
    review_status: str = Field(description="PENDING, OWNER_CHECKED or PROFESSIONALLY_VERIFIED")
    review_note: str = Field(description="The review status in English words, for exports")
    review_on: date | None = Field(default=None, description="Date of the check, if checked")
    review_by: str = Field(default="", description="Who checked, if checked")
    verified_here: bool = Field(description="From this workspace's own verification record")
    citations: list[RuleCitationOut]
    gaps: list[str] = Field(description="NO_SOURCE, NO_LOCATOR")
    cases: RuleCaseCount = Field(description="This version's test cases by result (M9-2)")


class RuleSourceOut(Schema):
    id: str
    publisher: str
    title: str
    language: str
    url: str
    retrieved_on: date | None
    document_sha256: str
    note: str
    cited_by: list[str] = Field(description="The versions that cite it, as pack/version")
    gaps: list[str] = Field(description="NO_LINK, NO_PUBLISHER, NO_RETRIEVAL_DATE")


class RuleRegistryOut(Schema):
    versions: list[RuleVersionOut]
    sources: list[RuleSourceOut]


@router.get(BASE, response=RuleRegistryOut)
@requires("tenancy.workspace.read")
def registry(request: HttpRequest, slug: str, entity_id: UUID) -> RuleRegistryOut:
    """Every rule version of the entity's jurisdiction and the sources they cite, with gaps."""
    ctx = workspace_ctx(request, slug, entity_id)
    found = services.versions(ctx, entity_id)
    counts = case_counts(run_all())
    mine = services.latest_verifications(ctx)
    library = services.sources_by_id({c["source"] for v in found for c in v.citations})
    cited: dict[str, list[str]] = {}
    out = []
    for v in found:
        state = services.status(v, mine)
        for c in v.citations:
            cited.setdefault(c["source"], []).append(f"{v.pack}/{v.version}")
        out.append(RuleVersionOut(
            pack=v.pack, pack_title=services.title(v.pack),
            pack_title_el=services.title(v.pack, "el"), version=v.version,
            effective_from=v.effective_from, effective_to=v.effective_to,
            content_hash=v.content_hash, review_status=state.status, review_note=state.label,
            review_on=state.on, review_by=state.by,
            verified_here=state.workspace,
            citations=[RuleCitationOut(source=c["source"], title=library[c["source"]].title,
                                   locator=c["locator"], note=c.get("note", ""))
                       for c in v.citations],
            gaps=services.gaps_of_version(v),
            cases=counts.get((v.pack, v.version), RuleCaseCount(passed=0, failed=0, known=0)),
        ))  # fmt: skip
    sources = [RuleSourceOut(id=s.id, publisher=s.publisher, title=s.title, language=s.language,
                         url=s.url, retrieved_on=s.retrieved_on,
                         document_sha256=s.document_sha256, note=s.note, cited_by=cited[s.id],
                         gaps=services.gaps_of_source(s))
               for s in sorted(library.values(), key=lambda s: (s.publisher, s.title))]  # fmt: skip
    return RuleRegistryOut(versions=out, sources=sources)


class RuleVerificationIn(Schema):
    pack: str = Field(min_length=1, max_length=40)
    versions: list[str] = Field(default_factory=list, max_length=50)
    outcome: Literal["VERIFIED", "WITHDRAWN"] = "VERIFIED"
    professional: str = Field(min_length=1, max_length=200)
    qualification: str = Field(min_length=1, max_length=200,
                               description="Qualification or register number")  # fmt: skip
    verified_on: date
    scope: str = Field(min_length=1, max_length=2000, description="What was verified")
    reference: str = Field(default="", max_length=500, description="e.g. the engagement letter")


class RuleVerificationOut(Schema):
    id: UUID
    pack: str
    versions: list[str]
    outcome: str
    professional: str
    qualification: str
    verified_on: date
    scope: str
    reference: str
    recorded_by: str
    recorded_at: str


def _verification_out(r: ProfessionalVerification) -> RuleVerificationOut:
    return RuleVerificationOut(id=r.id, pack=r.pack, versions=list(r.versions), outcome=r.outcome,
                           professional=r.professional, qualification=r.qualification,
                           verified_on=r.verified_on, scope=r.scope, reference=r.reference,
                           recorded_by=r.recorded_by.email,
                           recorded_at=r.created_at.isoformat())  # fmt: skip


@router.get(f"{BASE}/verifications", response=list[RuleVerificationOut])
@requires("tenancy.workspace.read")
def verifications(request: HttpRequest, slug: str, entity_id: UUID) -> list[RuleVerificationOut]:
    """This workspace's record of professional verifications, the most recent first."""
    ctx = workspace_ctx(request, slug, entity_id)
    return [_verification_out(r) for r in services.verification_history(ctx, entity_id)]


@router.post(f"{BASE}/verifications", response={201: RuleVerificationOut})
@requires(services.VERIFY)
def record_verification(
    request: HttpRequest, slug: str, entity_id: UUID, payload: RuleVerificationIn
) -> Status[RuleVerificationOut]:
    """Record that a professional this workspace engaged verified versions of a rule pack (or
    withdrew that verification). Applies to this workspace only; needs a recent sign-in."""
    ctx = workspace_ctx(request, slug, entity_id)
    require_recent_auth(request.session, request.path)
    found = services.record_verification(
        ctx, entity_id, services.VerificationInput(**payload.model_dump())
    )
    return Status(201, _verification_out(found))


# --- test cases (M9-2, #315) ---------------------------------------------------------------------


def case_counts(results: list[Result]) -> dict[tuple[str, str], RuleCaseCount]:
    counts: dict[tuple[str, str], RuleCaseCount] = {}
    for r in results:
        key = (r.case.pack, r.case.version)
        c = counts.get(key, RuleCaseCount(passed=0, failed=0, known=0))
        counts[key] = RuleCaseCount(
            passed=c.passed + (r.outcome == "PASSED"),
            failed=c.failed + (r.outcome in ("FAILED", "ERROR")),
            known=c.known + (r.outcome == "KNOWN_DISAGREEMENT"),
        )
    return counts


class RuleCaseSourceOut(Schema):
    title: str
    url: str
    locator: str


class RuleCaseOut(Schema):
    id: str
    pack: str
    version: str
    tag: str = Field(description="OFFICIAL_EXAMPLE, CURATOR or REGRESSION")
    title: str
    source: RuleCaseSourceOut
    inputs: dict[str, Any]
    expected: dict[str, Any]
    outcome: str = Field(description="PASSED, FAILED, KNOWN_DISAGREEMENT or ERROR")
    differences: dict[str, dict[str, Any]] = Field(description="Output: expected and got")
    error: str
    known_disagreement: str


@router.get(f"{BASE}/cases", response=list[RuleCaseOut])
@requires("tenancy.workspace.read")
def rule_cases(request: HttpRequest, slug: str, entity_id: UUID) -> list[RuleCaseOut]:
    """Every test case of the entity's jurisdiction's rules, run now against its version."""
    ctx = workspace_ctx(request, slug, entity_id)
    jurisdiction = services.jurisdiction(ctx, entity_id)
    return [RuleCaseOut(id=r.case.id, pack=r.case.pack, version=r.case.version, tag=r.case.tag,
                        title=r.case.title,
                        source=RuleCaseSourceOut(**r.case.source.model_dump()),
                        inputs=r.case.inputs, expected=r.case.expected, outcome=r.outcome,
                        differences=r.differences, error=r.error,
                        known_disagreement=r.case.known_disagreement)
            for r in run_all(f"{jurisdiction}.")]  # fmt: skip


# --- "Rules revised since" (M9-5, #318; ADR-0090) ------------------------------------------------


class RuleRevisionOut(Schema):
    subject: Literal["VAT_RETURN", "PAY_RUN"]
    subject_id: UUID
    label: str
    period_start: date
    period_end: date
    prepared_at: datetime
    change: Literal["CORRECTION", "NEW_VERSION"]
    what: str
    effective_from: date | None
    source: str
    changed_at: datetime


def revision_out(f: RevisionFlag) -> RuleRevisionOut:
    return RuleRevisionOut(**f.as_dict())


@router.get(f"{BASE}/revisions", response=list[RuleRevisionOut])
@requires("tenancy.workspace.read")
def revisions(request: HttpRequest, slug: str, entity_id: UUID) -> list[RuleRevisionOut]:
    """Finalised or filed VAT returns and posted pay runs of the entity whose rules were
    corrected or replaced, for their period, after they were prepared. Their figures are never
    changed; each owning module decides what covers its computations (and who may see them)."""
    ctx = workspace_ctx(request, slug, entity_id)
    return [revision_out(f) for f in flags(ctx, entity_id)]
