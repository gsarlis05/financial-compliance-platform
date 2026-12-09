"""Reading the registry for a workspace, and recording a professional's verification (M9-1).

The review status of a version is, in order: the workspace's latest professional verification of
its pack, if that covers the version; the row's own professional flag; the platform's review
record (ADR-0071, ``reviews.json``). A check by the owner is never shown as a verification.
"""

from dataclasses import dataclass
from datetime import date
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from fcp.core import reviews
from fcp.core.errors import NotFoundError, ValidationFailedError
from fcp.modules.audit_log.api import record as audit
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .models import ProfessionalVerification, RuleSource, RuleVersion
from .registry import KINDS

READ = "tenancy.workspace.read"
VERIFY = "tax.rules.verify"


@dataclass(frozen=True)
class Status:
    status: reviews.Status
    label: str
    workspace: bool  # True: from this workspace's own verification record
    on: date | None = None  # the date of the check, for screens that word it themselves
    by: str = ""  # who checked: for a professional, the name and qualification


def gaps_of_source(s: RuleSource) -> list[str]:
    found = []
    if not s.url:
        found.append("NO_LINK")
    if not s.publisher:
        found.append("NO_PUBLISHER")
    if s.retrieved_on is None:
        found.append("NO_RETRIEVAL_DATE")
    return found


def gaps_of_version(v: RuleVersion) -> list[str]:
    if not v.citations:
        return ["NO_SOURCE"]
    return ["NO_LOCATOR"] if any(not c["locator"] for c in v.citations) else []


def latest_verifications(ctx: WorkspaceContext) -> dict[str, ProfessionalVerification]:
    """The latest record per pack in this workspace (row-level security limits it to it)."""
    found: dict[str, ProfessionalVerification] = {}
    for r in ProfessionalVerification.objects.filter(tenant_id=ctx.tenant.id).order_by(
        "created_at", "id"
    ):
        found[r.pack] = r
    return found


def status(v: RuleVersion, mine: dict[str, ProfessionalVerification]) -> Status:
    record = mine.get(v.pack)
    if record and record.outcome == record.Outcome.VERIFIED and v.version in record.versions:
        who = f"{record.professional} ({record.qualification})"
        return Status("PROFESSIONALLY_VERIFIED",
                      f"Verified by {who} on {record.verified_on:%d/%m/%Y} for this workspace.",
                      True, record.verified_on, who)  # fmt: skip
    if v.verified:
        return Status("PROFESSIONALLY_VERIFIED", "Verified by a professional.", False)
    found = reviews.review(v.review_subject)
    return Status(found.status, found.label(), False, found.on, found.by)


def versions(ctx: WorkspaceContext, entity_id: UUID) -> list[RuleVersion]:
    """Every registered version of the entity's jurisdiction, by pack and start."""
    entity = get_entity(ctx, entity_id, READ)
    return list(RuleVersion.objects.filter(jurisdiction=entity.jurisdiction)
                .order_by("pack", "effective_from", "version"))  # fmt: skip


def jurisdiction(ctx: WorkspaceContext, entity_id: UUID) -> str:
    return get_entity(ctx, entity_id, READ).jurisdiction


def sources_by_id(ids: set[str]) -> dict[str, RuleSource]:
    return {s.id: s for s in RuleSource.objects.filter(id__in=ids)}


def title(pack: str, lang: str = "en") -> str:
    kind = pack.split(".", 1)[1]
    en, el = KINDS.get(kind, (kind, kind))
    return el if lang == "el" else en


@dataclass(frozen=True)
class VerificationInput:
    pack: str
    versions: list[str]
    outcome: str
    professional: str
    qualification: str
    verified_on: date
    scope: str
    reference: str = ""


def _invalid(field: str, message: str) -> ValidationFailedError:
    return ValidationFailedError(message, field_errors={field: [message]})


def record_verification(ctx: WorkspaceContext, entity_id: UUID,
                        data: VerificationInput) -> ProfessionalVerification:  # fmt: skip
    """Append a professional's verification (or its withdrawal) for versions of a pack."""
    entity = get_entity(ctx, entity_id, VERIFY)
    known = set(RuleVersion.objects.filter(pack=data.pack, jurisdiction=entity.jurisdiction)
                .values_list("version", flat=True))  # fmt: skip
    if not known:
        raise NotFoundError(f"There is no rule pack {data.pack} for {entity.jurisdiction}.")
    unknown = sorted(set(data.versions) - known)
    if unknown:
        raise _invalid("versions", f"Not versions of {data.pack}: {', '.join(unknown)}.")
    if data.outcome == ProfessionalVerification.Outcome.VERIFIED and not data.versions:
        raise _invalid("versions", "Name the versions the professional verified.")
    if data.verified_on > timezone.localdate():
        raise _invalid("verified_on", "The verification date cannot be in the future.")
    with transaction.atomic():
        found = ProfessionalVerification.objects.create(
            tenant_id=ctx.tenant.id,
            pack=data.pack,
            versions=sorted(set(data.versions)),
            outcome=data.outcome,
            professional=data.professional.strip(),
            qualification=data.qualification.strip(),
            verified_on=data.verified_on,
            scope=data.scope.strip(),
            reference=data.reference.strip(),
            recorded_by=ctx.user,
        )
        audit(tenant_id=ctx.tenant.id, actor_user_id=ctx.user.id,
              action="rules.verification.recorded", subject_type="rule_pack",
              subject_id=found.id, entity_id=entity.id,
              changes={"pack": data.pack, "versions": ", ".join(found.versions),
                       "outcome": data.outcome, "professional": found.professional,
                       "qualification": found.qualification,
                       "verified_on": data.verified_on.isoformat()})  # fmt: skip
    return found


def verification_history(ctx: WorkspaceContext, entity_id: UUID) -> list[ProfessionalVerification]:
    entity = get_entity(ctx, entity_id, READ)
    packs = set(RuleVersion.objects.filter(jurisdiction=entity.jurisdiction)
                .values_list("pack", flat=True))  # fmt: skip
    return list(ProfessionalVerification.objects.filter(tenant_id=ctx.tenant.id, pack__in=packs)
                .select_related("recorded_by").order_by("-created_at", "-id"))  # fmt: skip
