"""Posted journals (#289), like the general ledger registers of the owner's accounting system.

One row per batch of lines sent together from a journal tab; every other entry (an invoice's, a
split entry, an import) is a row of its own. An edit of a posted entry (its reversal and the
corrected entry, see ``corrections.edit``) joins the row of the entry it edits. Drafts and voided
entries are not shown: they never reached the books or the approver.

Rows are numbered in the order they were made, so row 1 is the first ever sent.
"""

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from uuid import UUID

from django.db.models import Prefetch

from fcp.core.errors import NotFoundError
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .models import JournalEntry, JournalLine, PostingBatch

Status = JournalEntry.Status
SHOWN = (Status.SUBMITTED, Status.APPROVED, Status.POSTED, Status.REJECTED)
WAITING = (Status.SUBMITTED, Status.APPROVED)


@dataclass
class Row:
    key: str  # "b-<batch id>" or "e-<entry id>"
    no: int
    created_at: datetime
    user: str
    journal: str
    journal_name: str
    entries: int = 0
    posted: int = 0
    waiting: int = 0
    sent_back: int = 0
    first_entry: str = ""
    last_entry: str = ""
    total: Decimal = Decimal(0)
    members: list[JournalEntry] = field(default_factory=list)


def name(user: object) -> str:
    return (getattr(user, "display_name", "") or getattr(user, "email", "")) if user else ""


def ref(entry: JournalEntry) -> str:
    """How an entry is named: its journal and number once posted."""
    return f"{entry.journal.code}-{entry.entry_no}" if entry.entry_no else ""


def _root(entry: JournalEntry, by_id: dict[UUID, JournalEntry]) -> JournalEntry:
    """The first entry of a chain of edits (an edit of an edit joins the same row)."""
    seen: set[UUID] = set()
    while entry.edit_of_id and entry.edit_of_id in by_id and entry.id not in seen:
        seen.add(entry.id)
        entry = by_id[entry.edit_of_id]
    return entry


def _rows(ctx: WorkspaceContext, entity_id: UUID) -> list[Row]:
    entity = get_entity(ctx, entity_id, "ledger.entry.read")
    found = list(
        JournalEntry.objects.filter(legal_entity=entity, status__in=SHOWN)
        .select_related("journal", "prepared_by")
        .prefetch_related(Prefetch("lines", queryset=JournalLine.objects.only("entry_id", "debit")))
        .order_by("created_at", "id")
    )
    by_id = {e.id: e for e in found}
    batches = {b.id: b for b in PostingBatch.objects.filter(legal_entity=entity)
               .select_related("journal", "created_by")}  # fmt: skip
    groups: dict[str, list[JournalEntry]] = defaultdict(list)
    for entry in found:
        root = _root(entry, by_id)
        key = f"b-{root.batch_id}" if root.batch_id else f"e-{root.id}"
        groups[key].append(entry)
    rows: list[Row] = []
    for key, members in groups.items():
        batch = batches.get(UUID(key[2:])) if key.startswith("b-") else None
        head = members[0]
        journal = batch.journal if batch else head.journal
        row = Row(key=key, no=0, created_at=batch.created_at if batch else head.created_at,
                  user=name(batch.created_by if batch else head.prepared_by),
                  journal=journal.code, journal_name=journal.name, members=members)  # fmt: skip
        for entry in members:
            row.entries += 1
            row.posted += entry.status == Status.POSTED
            row.waiting += entry.status in WAITING
            row.sent_back += entry.status == Status.REJECTED
            row.total += sum((ln.debit for ln in entry.lines.all()), Decimal(0))
        numbered = sorted((e for e in members if e.entry_no), key=lambda e: e.posting_seq or 0)
        if numbered:
            row.first_entry, row.last_entry = ref(numbered[0]), ref(numbered[-1])
        rows.append(row)
    rows.sort(key=lambda r: r.created_at)
    for i, row in enumerate(rows, start=1):
        row.no = i
    return rows


def registers(ctx: WorkspaceContext, entity_id: UUID) -> list[Row]:
    """All rows, the newest first."""
    return list(reversed(_rows(ctx, entity_id)))


def register(ctx: WorkspaceContext, entity_id: UUID, key: str) -> tuple[Row, list[JournalEntry]]:
    """One row and its entries in full, in the order they were made."""
    row = next((r for r in _rows(ctx, entity_id) if r.key == key), None)
    if row is None:
        raise NotFoundError("There is no such posted journal.")
    full = (JournalEntry.objects.filter(id__in=[e.id for e in row.members])
            .select_related("journal", "prepared_by", "approved_by", "posted_by")
            .prefetch_related("lines__account", "lines__counterparty", "lines__vat_code",
                              "lines__dimension_tags__value", "lines__dimension_tags__dimension")
            .order_by("created_at", "id"))  # fmt: skip
    return row, list(full)


@dataclass(frozen=True)
class Edit:
    """One edit of a posted entry: its reversal, the corrected entry and who approved them."""

    reversal: JournalEntry
    corrected: JournalEntry


def edits_of(entry: JournalEntry) -> list[Edit]:
    """The edits made of an entry that were not sent back, the oldest first."""
    made = list(JournalEntry.objects.filter(legal_entity_id=entry.legal_entity_id,
                                            edit_of_id=entry.id)
                .exclude(status__in=[Status.VOID, Status.REJECTED])
                .select_related("journal", "approved_by", "prepared_by")
                .order_by("created_at"))  # fmt: skip
    reversals = [e for e in made if e.entry_type == JournalEntry.EntryType.REVERSAL]
    corrected = [e for e in made if e.entry_type != JournalEntry.EntryType.REVERSAL]
    return [Edit(r, c) for r, c in zip(reversals, corrected, strict=False)]
