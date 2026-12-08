"""Judgment records (M9-4, #317; brief 28; ADR-0089).

The box rules never guess: a VAT line they cannot map is an exception. A **judgment** is a
person's decision on such a case for one entity: the question, the decision (the boxes the lines
go to, or that they are excluded), the rationale with its sources and locators, optional evidence,
and the lines it covers: a VAT category and line kind, a date window and, optionally, named
entries. With ``uncertain`` set, every return and export relying on it says "interpretation
uncertain: professional review recommended".

- **Prepare** (``tax.vat.prepare``): a judgment starts as proposed. It may supersede an approved
  judgment of the same entity.
- **Approve or reject** (``tax.judgment.approve``): never by its preparer, except in a one-person
  workspace, where it is recorded as self-approved (ADR-0055). The preparer may withdraw their own
  proposal (recorded as rejected). When a superseding judgment is approved, the one it supersedes
  becomes superseded.
- An approved judgment never changes (database trigger); returns prepared after its approval rely
  on it, earlier returns keep their snapshot. Every step is audited.
"""

from dataclasses import dataclass
from datetime import date
from typing import Any
from uuid import UUID

from django.db import transaction
from django.db.models import Max
from django.utils import timezone

from fcp.core.errors import (
    ConflictError,
    NotFoundError,
    PermissionDeniedError,
    ValidationFailedError,
)
from fcp.modules.audit_log.api import record as audit
from fcp.modules.tenancy.api import WorkspaceContext, get_entity, self_approval_allowed

from .boxes import ALL_BOXES, ruleset
from .models import LINE_KINDS, VatJudgment

READ, PREPARE, APPROVE = "tax.vat.read", "tax.vat.prepare", "tax.judgment.approve"
Status = VatJudgment.Status
FORMULA_BOXES = ("3", "5")  # worked out from other boxes, never mapped to
UNCERTAIN = "Interpretation uncertain: professional review recommended."


def _invalid(field: str, message: str) -> ValidationFailedError:
    return ValidationFailedError(message, field_errors={field: [message]})


def _audit(ctx: WorkspaceContext, action: str, j: VatJudgment, **changes: object) -> None:
    audit(tenant_id=ctx.tenant.id, actor_user_id=ctx.user.id, action=f"tax.judgment.{action}",
          subject_type="vat_judgment", subject_id=j.id, entity_id=j.legal_entity_id,
          changes={"number": name(j), **changes})  # fmt: skip


def name(j: VatJudgment) -> str:
    return f"J-{j.number}"


def categories(rules: str = "CY-VAT-BOXES@1") -> list[str]:
    data = ruleset(rules)
    return sorted({r["category"] for part in ("rules", "excluded", "unsupported")
                   for r in data[part]})  # fmt: skip


@dataclass(frozen=True)
class Source:
    title: str
    publisher: str = ""
    url: str = ""
    locator: str = ""


@dataclass(frozen=True)
class JudgmentInput:
    question: str
    decision: str
    rationale: str
    sources: list[Source]
    category: str
    line_kind: str
    applies_from: date
    outcome: str
    boxes: list[str]
    applies_to: date | None = None
    entries: list[str] | None = None
    evidence: str = ""
    uncertain: bool = False
    supersedes: UUID | None = None


def _check(data: JudgmentInput) -> tuple[list[str], list[dict[str, str]], list[str]]:
    """The boxes, sources and entries as stored; refused with the field that is wrong."""
    for field in ("question", "decision", "rationale"):
        if not getattr(data, field).strip():
            raise _invalid(field, "Say what the judgment is about, what it decides and why.")
    if data.category not in categories():
        raise _invalid("category", "Choose one of the VAT categories.")
    if data.line_kind not in LINE_KINDS:
        raise _invalid("line_kind", "Choose output VAT, input VAT, a net sale or a net purchase.")
    if data.applies_to is not None and data.applies_to < data.applies_from:
        raise _invalid("applies_to", "The window ends before it starts.")
    boxes = list(dict.fromkeys(b.strip().upper() for b in data.boxes))
    bad = [b for b in boxes if b not in ALL_BOXES or b in FORMULA_BOXES]
    if bad:
        raise _invalid("boxes", f"Not boxes a line can go to: {', '.join(bad)} (Boxes 3 and 5 "
                       "are worked out).")  # fmt: skip
    if data.outcome not in VatJudgment.Outcome.values:
        raise _invalid("outcome", "A judgment maps the lines to boxes or excludes them.")
    if (data.outcome == "MAPPED") != bool(boxes):
        raise _invalid("boxes", "A mapping needs at least one box; an exclusion has none.")
    sources = [{"title": s.title.strip(), "publisher": s.publisher.strip(), "url": s.url.strip(),
                "locator": s.locator.strip()} for s in data.sources]  # fmt: skip
    if not sources or any(not s["title"] or not s["locator"] for s in sources):
        raise _invalid("sources", "Name at least one source, each with its article, paragraph "
                       "or page.")  # fmt: skip
    entries = sorted({e.strip() for e in data.entries or [] if e.strip()})
    return boxes, sources, entries


def _get(ctx: WorkspaceContext, entity_id: UUID, judgment_id: UUID, permission: str,
         lock: bool = False) -> VatJudgment:  # fmt: skip
    entity = get_entity(ctx, entity_id, permission)
    rows = VatJudgment.objects.select_for_update() if lock else VatJudgment.objects
    found = rows.filter(legal_entity=entity, id=judgment_id).first()
    if found is None:
        raise NotFoundError("Judgment not found.")
    return found


def listed(ctx: WorkspaceContext, entity_id: UUID) -> list[VatJudgment]:
    entity = get_entity(ctx, entity_id, READ)
    return list(VatJudgment.objects.filter(legal_entity=entity).order_by("-number"))


def get(ctx: WorkspaceContext, entity_id: UUID, judgment_id: UUID) -> VatJudgment:
    return _get(ctx, entity_id, judgment_id, READ)


@transaction.atomic
def prepare(ctx: WorkspaceContext, entity_id: UUID, data: JudgmentInput) -> VatJudgment:
    entity = get_entity(ctx, entity_id, PREPARE)
    boxes, sources, entries = _check(data)
    if data.supersedes is not None:
        earlier = VatJudgment.objects.filter(legal_entity=entity, id=data.supersedes).first()
        if earlier is None or earlier.status != Status.APPROVED:
            raise _invalid("supersedes", "Only an approved judgment of this entity can be "
                           "superseded.")  # fmt: skip
        if VatJudgment.objects.filter(supersedes=earlier, status=Status.PROPOSED).exists():
            raise ConflictError(f"{name(earlier)} already has a proposed replacement.")
    # Numbers are per entity; the entity's judgments are locked while one is numbered.
    list(VatJudgment.objects.select_for_update().filter(legal_entity=entity).values("id"))
    top = VatJudgment.objects.filter(legal_entity=entity).aggregate(n=Max("number"))["n"] or 0
    j = VatJudgment.objects.create(
        tenant=ctx.tenant, legal_entity=entity, number=top + 1, question=data.question.strip(),
        decision=data.decision.strip(), rationale=data.rationale.strip(), sources=sources,
        evidence=data.evidence.strip(), uncertain=data.uncertain, category=data.category,
        line_kind=data.line_kind, applies_from=data.applies_from, applies_to=data.applies_to,
        entries=entries, outcome=data.outcome, boxes=boxes, supersedes_id=data.supersedes,
        created_by=ctx.user,
    )  # fmt: skip
    _audit(ctx, "prepared", j, category=j.category, line_kind=j.line_kind, outcome=j.outcome,
           boxes=j.boxes, applies_from=j.applies_from.isoformat(),
           applies_to=j.applies_to.isoformat() if j.applies_to else None, entries=j.entries,
           uncertain=j.uncertain,
           supersedes=name(j.supersedes) if j.supersedes else None)  # fmt: skip
    return j


@transaction.atomic
def approve(ctx: WorkspaceContext, entity_id: UUID, judgment_id: UUID,
            note: str = "") -> VatJudgment:  # fmt: skip
    j = _get(ctx, entity_id, judgment_id, APPROVE, lock=True)
    if j.status != Status.PROPOSED:
        raise ConflictError("Only a proposed judgment can be approved.")
    own = j.created_by_id == ctx.user.id
    if own and not self_approval_allowed(ctx):
        raise PermissionDeniedError("The person who prepared a judgment cannot also approve it.")
    now = timezone.now()
    j.status, j.decided_by, j.decided_at = Status.APPROVED, ctx.user, now
    j.decision_note, j.self_approved = note.strip()[:500], own
    j.save()
    _audit(ctx, "approved", j, self_approved=own, note=j.decision_note)
    if j.supersedes_id:
        earlier = VatJudgment.objects.select_for_update().get(id=j.supersedes_id)
        if earlier.status != Status.APPROVED:
            raise ConflictError(f"{name(earlier)} is no longer in force; nothing to supersede.")
        earlier.status, earlier.superseded_at = Status.SUPERSEDED, now
        earlier.save(update_fields=["status", "superseded_at"])
        _audit(ctx, "superseded", earlier, by=name(j))
    return j


@transaction.atomic
def reject(ctx: WorkspaceContext, entity_id: UUID, judgment_id: UUID, note: str) -> VatJudgment:
    """Rejected by an approver, or withdrawn by its preparer, with the reason."""
    j = _get(ctx, entity_id, judgment_id, READ, lock=True)
    if j.created_by_id != ctx.user.id:
        ctx.authorize(APPROVE)
    else:
        ctx.authorize(PREPARE)
    if j.status != Status.PROPOSED:
        raise ConflictError("Only a proposed judgment can be rejected or withdrawn.")
    note = note.strip()
    if not note:
        raise _invalid("note", "Say why.")
    j.status, j.decided_by, j.decided_at = Status.REJECTED, ctx.user, timezone.now()
    j.decision_note = note[:500]
    j.save()
    _audit(ctx, "withdrawn" if j.created_by_id == ctx.user.id else "rejected", j,
           note=j.decision_note)  # fmt: skip
    return j


def as_ref(j: VatJudgment) -> dict[str, Any]:
    """What a return pins of a judgment it relies on, and what the computation reads."""
    return {
        "id": str(j.id), "number": name(j), "question": j.question, "decision": j.decision,
        "rationale": j.rationale, "sources": j.sources, "evidence": j.evidence,
        "uncertain": j.uncertain, "category": j.category, "line": j.line_kind,
        "applies_from": j.applies_from.isoformat(),
        "applies_to": j.applies_to.isoformat() if j.applies_to else None,
        "entries": j.entries, "outcome": j.outcome, "boxes": j.boxes,
        "approved_at": j.decided_at.isoformat(timespec="seconds") if j.decided_at else None,
        "self_approved": j.self_approved,
    }  # fmt: skip


def in_force(entity_id: UUID, start: date, end: date) -> list[dict[str, Any]]:
    """The entity's approved judgments whose window overlaps the period."""
    rows = VatJudgment.objects.filter(legal_entity_id=entity_id, status=Status.APPROVED,
                                      applies_from__lte=end).order_by("number")  # fmt: skip
    return [as_ref(j) for j in rows if j.applies_to is None or j.applies_to >= start]
