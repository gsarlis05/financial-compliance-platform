"""Journal entries: drafting, approval workflow and posting (doc 05 §2-3, backlog M1-8).

Lifecycle: DRAFT -> SUBMITTED -> APPROVED -> POSTED, with REJECTED (back to editing) and VOID.
The database enforces the same invariants independently (migration 0004): balance, one positive
side per line, immutability of posted rows and period status.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from typing import Any
from uuid import UUID

from django.apps import apps
from django.db import IntegrityError, connection, transaction
from django.utils import timezone

from fcp.core.errors import NotFoundError, ValidationFailedError
from fcp.core.money import Money, MoneyError
from fcp.modules.audit_log.api import record as audit
from fcp.modules.tenancy.api import (
    LegalEntity,
    Tenant,
    WorkspaceContext,
    get_entity,
    self_approval_allowed,
)

from . import dimensions, fx
from .errors import (
    AccountNotPostableError,
    ApprovalRequiredError,
    ApprovalStaleError,
    CounterpartyInvalidError,
    CounterpartyRequiredError,
    FiscalYearClosedError,
    InvalidLineError,
    InvalidStateError,
    NoPeriodError,
    PeriodLockedError,
    PeriodSoftClosedError,
    PostingRejectedByDatabaseError,
    SegregationOfDutiesError,
    TooFewLinesError,
    UnbalancedEntryError,
    VatCodeInvalidError,
    VatCodeRequiredError,
)
from .models import (
    Account,
    EntrySequence,
    FiscalYear,
    Journal,
    JournalEntry,
    JournalLine,
    LedgerSettings,
    LineDimension,
    Period,
    PostingCounter,
    VatCode,
)
from .periods import period_for_date

Status = JournalEntry.Status
EDITABLE = (Status.DRAFT, Status.REJECTED)
# The journals every entity has (#275); more are added by hand. Each numbers its own entries.
DEFAULT_JOURNALS = {"PJ": "Purchases", "SJ": "Sales", "BJ": "Bank", "GJ": "General journal"}


@dataclass(frozen=True)
class LineInput:
    account_id: UUID
    debit: str = "0"
    credit: str = "0"
    memo: str = ""
    dimension_value_ids: tuple[UUID, ...] = ()
    counterparty_id: UUID | None = None
    reference: str = ""
    due_date: date | None = None
    vat_code_id: str | None = None
    # VAT details (V1-2b): see ``JournalLine``; amounts as strings like debit and credit.
    tax_point: date | None = None
    vat_recovery_percent: str | None = None
    vat_blocked: str | None = None
    # Foreign currency (V1-2h): the line's amount in its currency, the rate (functional units per
    # unit) of the transaction's date and time, when that rate applied and where it comes from.
    # The debit or credit above is then that amount converted, rounded half up to the cent.
    txn_currency: str | None = None
    txn_amount: str | None = None
    exchange_rate: str | None = None
    rate_at: datetime | None = None
    rate_source: str = ""
    # V1-2h2: an exchange difference on the position in ``txn_currency`` (no foreign amount; the
    # rate revalued at, none when realised). Set by the exchange-differences service only.
    fx_difference: str = ""
    # The other party's document number (#287), e.g. the supplier's invoice no.
    external_document_no: str = ""


@dataclass(frozen=True)
class EntryInput:
    accounting_date: date
    description: str
    lines: Sequence[LineInput]
    document_date: date | None = None
    journal_code: str = "GJ"
    use_adjustment_period: bool = False
    currency: str | None = None  # the transaction currency; None: the functional currency


# --- settings, journals ----------------------------------------------------------------------


def ledger_settings(ctx: WorkspaceContext, entity_id: UUID) -> LedgerSettings:
    """The entity's controls, created with a kind-appropriate default on first use."""
    found: LedgerSettings | None = LedgerSettings.objects.filter(legal_entity_id=entity_id).first()
    if found is not None:
        return found
    policy = (
        LedgerSettings.Approval.NONE
        if ctx.tenant.kind == Tenant.Kind.PERSONAL
        else LedgerSettings.Approval.ALWAYS
    )
    # Race-safe first use: concurrent requests may both try to create the default row.
    LedgerSettings.objects.bulk_create(
        [
            LedgerSettings(
                tenant=ctx.tenant,
                legal_entity_id=entity_id,
                approval_policy=policy,
                updated_by=ctx.user,
            )
        ],
        ignore_conflicts=True,
    )
    created: LedgerSettings = LedgerSettings.objects.get(legal_entity_id=entity_id)
    return created


@transaction.atomic
def update_settings(
    ctx: WorkspaceContext, entity_id: UUID, *, approval_policy: str, threshold: str | None
) -> LedgerSettings:
    entity = get_entity(ctx, entity_id, "ledger.settings.manage")
    current = ledger_settings(ctx, entity.id)
    if approval_policy == LedgerSettings.Approval.THRESHOLD:
        if threshold is None:
            raise InvalidLineError(
                "A threshold amount is required for the threshold policy.",
                field_errors={"approval_threshold": ["required"]},
            )
        amount = Money.of(threshold, entity.functional_currency)
        if amount.is_negative() or not amount.is_rounded():
            raise InvalidLineError(
                "The threshold must be a non-negative amount in whole cents.",
                field_errors={"approval_threshold": ["invalid"]},
            )
    before = {
        "approval_policy": current.approval_policy,
        "approval_threshold": current.approval_threshold,
    }
    current.approval_policy = approval_policy
    current.approval_threshold = (
        Decimal(threshold)
        if approval_policy == LedgerSettings.Approval.THRESHOLD and threshold
        else None
    )
    current.updated_by = ctx.user
    current.save()
    audit(
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="ledger.settings.updated",
        subject_type="ledger_settings",
        subject_id=current.id,
        entity_id=entity.id,
        changes={
            "before": before,
            "after": {
                "approval_policy": current.approval_policy,
                "approval_threshold": current.approval_threshold,
            },
        },
    )
    return current


def _journal(ctx: WorkspaceContext, entity_id: UUID, code: str) -> Journal:
    journal: Journal | None = Journal.objects.filter(legal_entity_id=entity_id, code=code).first()
    if journal is not None:
        return journal
    if code not in DEFAULT_JOURNALS:
        raise InvalidLineError("Unknown journal.", field_errors={"journal": ["not found"]})
    Journal.objects.bulk_create(
        [
            Journal(
                tenant=ctx.tenant, legal_entity_id=entity_id, code=code, name=DEFAULT_JOURNALS[code]
            )
        ],
        ignore_conflicts=True,
    )
    created: Journal = Journal.objects.get(legal_entity_id=entity_id, code=code)
    return created


# --- validation -------------------------------------------------------------------------------


def _amount(value: str, currency: str, field: str) -> Money:
    try:
        money = Money.of(value, currency)
    except (MoneyError, TypeError):
        raise InvalidLineError(
            "Amounts must be decimal numbers.", field_errors={field: ["invalid"]}
        ) from None
    if money.is_negative():
        raise InvalidLineError("Amounts cannot be negative.", field_errors={field: ["negative"]})
    if not money.is_rounded():
        raise InvalidLineError(
            f"Amounts in {currency} have at most {money.currency.minor_units} decimal places.",
            field_errors={field: ["too many decimal places"]},
        )
    return money


def _check_currency(entity: Any, currency: str | None) -> None:
    """Entries are recorded in the functional currency (M6F-1, #80); a foreign currency is given
    per line, with its amount and rate (V1-2h)."""
    if currency is None or currency == entity.functional_currency:
        return
    message = (
        f"Entries are recorded in {entity.functional_currency}. For an amount in {currency}, "
        "give it on the line with its rate."
    )
    raise ValidationFailedError(message, field_errors={"currency": [message]})


def _validated_lines(
    entity: Any, lines: Sequence[LineInput], *, mirror: bool = False
) -> list[dict[str, Any]]:
    """Structural checks that apply to drafts too (each line: one side, positive, rounded; a
    foreign-currency line converted at its rate)."""
    entity_id, currency = entity.id, entity.functional_currency
    accounts = {
        a.id: a
        for a in Account.objects.filter(
            legal_entity_id=entity_id, id__in=[ln.account_id for ln in lines]
        )
    }
    tags = dimensions.resolve_tags(
        entity_id, [ln.dimension_value_ids for ln in lines], allow_inactive=mirror
    )
    _counterparties(entity_id, lines, allow_inactive=mirror)
    _vat_codes(entity_id, lines)
    result = []
    for i, line in enumerate(lines):
        debit = _amount(line.debit, currency, f"lines.{i}.debit")
        credit = _amount(line.credit, currency, f"lines.{i}.credit")
        if debit.is_zero() == credit.is_zero():
            raise InvalidLineError(
                "Each line needs either a debit or a credit amount greater than zero, not both.",
                field_errors={f"lines.{i}": ["exactly one of debit or credit must be positive"]},
            )
        account = accounts.get(line.account_id)
        if account is None:
            raise InvalidLineError(
                "The account does not exist in this entity's chart of accounts.",
                field_errors={f"lines.{i}.account_id": ["not found"]},
            )
        if not account.is_postable or account.status != Account.Status.ACTIVE:
            raise AccountNotPostableError(
                f"Account {account.code} is a heading or inactive and cannot be posted to.",
                field_errors={f"lines.{i}.account_id": ["not postable"]},
            )
        result.append(
            {
                "line_no": i + 1,
                "account": account,
                "debit": debit.amount,
                "credit": credit.amount,
                "memo": line.memo.strip(),
                "counterparty_id": line.counterparty_id,
                "reference": line.reference.strip(),
                "external_document_no": line.external_document_no.strip()[:35],
                "due_date": line.due_date,
                "vat_code_id": line.vat_code_id,
                **_vat_details(line, account, i, debit.amount - credit.amount),
                **fx.foreign_line(
                    entity,
                    i,
                    currency=line.txn_currency,
                    amount=line.txn_amount,
                    rate=line.exchange_rate,
                    rate_at=line.rate_at,
                    rate_source=line.rate_source,
                    functional=debit.amount - credit.amount,
                    difference=line.fx_difference,
                ),
                "tags": tags[i],
            }
        )
    return result


def _invalid(field: str, message: str) -> ValidationFailedError:
    return ValidationFailedError(message, field_errors={field: [message]})


def _vat_details(line: LineInput, account: Account, i: int, deductible: Decimal) -> dict[str, Any]:
    """Tax point, deductible share and blocked VAT (V1-2b). A tax point needs a VAT code; the
    deductible share and the blocked VAT belong to input VAT lines only, whose amount is the
    deductible VAT, so the line's amount and the blocked VAT must agree with the share."""
    field = f"lines.{i}"
    if line.tax_point is not None and not line.vat_code_id:
        raise _invalid(f"{field}.tax_point", f"Line {i + 1}: a tax point needs a VAT code.")
    if line.vat_recovery_percent is None and line.vat_blocked is None:
        return {"tax_point": line.tax_point, "vat_recovery_percent": None, "vat_blocked": None}
    if account.vat_role != Account.VatRole.INPUT:
        raise _invalid(f"{field}.vat_recovery_percent",
                       f"Line {i + 1}: a deductible share or blocked VAT belongs on an input VAT "
                       "line.")  # fmt: skip
    try:
        recovery = Decimal(line.vat_recovery_percent or "100")
        blocked = Decimal(line.vat_blocked or "0")
    except ArithmeticError:
        raise _invalid(f"{field}.vat_recovery_percent", "Enter numbers.") from None
    if not (0 <= recovery <= 100):
        raise _invalid(f"{field}.vat_recovery_percent",
                       f"Line {i + 1}: the deductible share is between 0 and 100%.")  # fmt: skip
    if blocked < 0 or blocked != blocked.quantize(Decimal("0.01")):
        raise _invalid(f"{field}.vat_blocked",
                       f"Line {i + 1}: blocked VAT is a positive amount in cents.")  # fmt: skip
    expected = ((abs(deductible) + blocked) * recovery / 100).quantize(Decimal("0.01"))
    if abs(abs(deductible) - expected) > Decimal("0.01"):
        raise _invalid(f"{field}.vat_blocked",
                       f"Line {i + 1}: {abs(deductible):.2f} deductible and {blocked:.2f} blocked "
                       f"do not make {recovery}% deductible.")  # fmt: skip
    return {"tax_point": line.tax_point, "vat_recovery_percent": recovery, "vat_blocked": blocked}


def _counterparties(
    entity_id: UUID, lines: Sequence[LineInput], *, allow_inactive: bool = False
) -> dict[UUID, Any]:
    """Counterparties referenced by the lines: must exist in this entity and be active.

    The register lives in the ``registers`` module; the model is looked up by label so the ledger
    does not import it (modules talk through public interfaces; doc 02 §1).
    """
    wanted = {ln.counterparty_id for ln in lines if ln.counterparty_id}
    if not wanted:
        return {}
    model = apps.get_model("registers", "Counterparty")
    found = {c.id: c for c in model.objects.filter(legal_entity_id=entity_id, id__in=wanted)}
    for i, ln in enumerate(lines):
        if ln.counterparty_id is None:
            continue
        counterparty = found.get(ln.counterparty_id)
        if counterparty is None:
            raise CounterpartyInvalidError(
                "The customer or supplier does not exist in this entity.",
                field_errors={f"lines.{i}.counterparty_id": ["not found"]},
            )
        if counterparty.status != "ACTIVE" and not allow_inactive:
            raise CounterpartyInvalidError(
                f"{counterparty.code} is inactive and cannot be used.",
                field_errors={f"lines.{i}.counterparty_id": ["inactive"]},
            )
    return found


def _vat_codes(entity_id: UUID, lines: Sequence[LineInput]) -> None:
    """VAT codes must exist in the catalogue of the entity's jurisdiction (dates: at submission)."""
    wanted = {ln.vat_code_id for ln in lines if ln.vat_code_id}
    if not wanted:
        return
    jurisdiction = LegalEntity.objects.filter(id=entity_id).values_list("jurisdiction", flat=True)
    found = set(
        VatCode.objects.filter(id__in=wanted, jurisdiction__in=jurisdiction).values_list(
            "id", flat=True
        )
    )
    for i, ln in enumerate(lines):
        if ln.vat_code_id and ln.vat_code_id not in found:
            raise VatCodeInvalidError(
                "Unknown VAT code for this entity's country.",
                field_errors={f"lines.{i}.vat_code_id": ["not found"]},
            )


def _check_vat(entry: JournalEntry, lines: list[JournalLine]) -> None:
    """VAT accounts need a code, and every code must be valid on the accounting date (AC-M2-3).
    A reversal is checked against its original's date, because it mirrors that entry."""
    day = entry.accounting_date
    if entry.entry_type == JournalEntry.EntryType.REVERSAL and entry.reverses_entry_id:
        day = JournalEntry.objects.values_list("accounting_date", flat=True).get(
            id=entry.reverses_entry_id
        )
    for ln in lines:
        field = f"lines.{ln.line_no - 1}.vat_code_id"
        if ln.account.vat_role and ln.vat_code_id is None:
            raise VatCodeRequiredError(
                f"Line {ln.line_no}: account {ln.account.code} is a VAT account; "
                "choose a VAT code.",
                field_errors={field: ["required"]},
            )
        code = ln.vat_code
        if code is not None and (
            (code.valid_from is not None and day < code.valid_from)
            or (code.valid_to is not None and day > code.valid_to)
        ):
            raise VatCodeInvalidError(
                f"Line {ln.line_no}: VAT code {code.code} is not valid on {day.isoformat()}.",
                field_errors={field: ["not valid on this date"]},
            )


def _check_complete(entry: JournalEntry) -> None:
    """Posting-level checks: at least two lines and balanced (AC-C1)."""
    lines = list(
        entry.lines.select_related("account", "vat_code").prefetch_related("dimension_tags__value")
    )
    if len(lines) < 2:
        raise TooFewLinesError("An entry needs at least two lines.")
    debits = sum((ln.debit for ln in lines), Decimal(0))
    credits = sum((ln.credit for ln in lines), Decimal(0))
    if debits != credits:
        raise UnbalancedEntryError(
            f"Debits ({debits:.2f}) and credits ({credits:.2f}) differ by "
            f"{abs(debits - credits):.2f}. Correct the lines so they balance.",
            field_errors={"lines": [f"difference {abs(debits - credits):.2f}"]},
        )
    for ln in lines:
        if not ln.account.is_postable or ln.account.status != Account.Status.ACTIVE:
            raise AccountNotPostableError(
                f"Account {ln.account.code} is a heading or inactive and cannot be posted to."
            )
    for ln in lines:
        if ln.account.control_type and ln.counterparty_id is None:
            raise CounterpartyRequiredError(
                f"Line {ln.line_no}: account {ln.account.code} is a control account; "
                "choose the customer or supplier.",
                field_errors={f"lines.{ln.line_no - 1}.counterparty_id": ["required"]},
            )
    _check_vat(entry, lines)
    # Reversals mirror the original, closing entries mirror posted balances (checked at posting).
    if entry.entry_type not in (JournalEntry.EntryType.REVERSAL, JournalEntry.EntryType.CLOSING):
        dimensions.check_rules(entry.legal_entity_id, lines)


def _hash_line(ln: JournalLine) -> list[Any]:
    row: list[Any] = [
        ln.line_no,
        str(ln.account_id),
        f"{ln.debit:.2f}",
        f"{ln.credit:.2f}",
        ln.memo,
    ]
    tags = sorted(str(t.value_id) for t in ln.dimension_tags.all())
    if tags:  # untagged lines hash exactly as before dimensions existed
        row.append(tags)
    if ln.vat_code_id:  # likewise for the VAT code
        row.append(f"vat={ln.vat_code_id}")
    if ln.tax_point or ln.vat_recovery_percent is not None:  # likewise for VAT details (V1-2b)
        row.append([ln.tax_point.isoformat() if ln.tax_point else "",
                    f"{ln.vat_recovery_percent:.2f}" if ln.vat_recovery_percent is not None else "",
                    f"{ln.vat_blocked:.2f}" if ln.vat_blocked is not None else ""])  # fmt: skip
    if ln.txn_currency:  # likewise for transaction-currency fields (M6F-1; rate's time V1-2h)
        row.append([ln.txn_currency, f"{ln.txn_debit:.4f}", f"{ln.txn_credit:.4f}",
                    f"{ln.exchange_rate:.10f}" if ln.exchange_rate is not None else "",
                    ln.rate_at.isoformat() if ln.rate_at else "", ln.rate_source])  # fmt: skip
        if ln.fx_difference:  # an exchange difference (V1-2h2); other lines hash as before
            row.append(f"fx={ln.fx_difference}")
    if ln.external_document_no:  # lines without one hash exactly as before (#287)
        row.append(f"ext={ln.external_document_no}")
    if ln.counterparty_id or ln.reference or ln.due_date:  # likewise for sub-ledger fields
        row.append(
            [
                str(ln.counterparty_id or ""),
                ln.reference,
                ln.due_date.isoformat() if ln.due_date else "",
            ]
        )
    return row


def content_hash(entry: JournalEntry) -> str:
    """Canonical hash of what is being approved; any change afterwards invalidates approval."""
    payload = {
        "legal_entity_id": str(entry.legal_entity_id),
        "journal_id": str(entry.journal_id),
        "entry_type": entry.entry_type,
        "accounting_date": entry.accounting_date.isoformat(),
        "document_date": entry.document_date.isoformat() if entry.document_date else None,
        "use_adjustment_period": entry.use_adjustment_period,
        "description": entry.description,
        "currency": entry.currency,
        "reverses_entry_id": str(entry.reverses_entry_id) if entry.reverses_entry_id else None,
        "related_entry_id": str(entry.related_entry_id) if entry.related_entry_id else None,
        "lines": [_hash_line(ln) for ln in sorted(entry.lines.all(), key=lambda x: x.line_no)],
    }
    if entry.edit_of_id:  # only when set, so entries made before #289 hash as they did
        payload["edit_of_id"] = str(entry.edit_of_id)
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


def _total(entry: JournalEntry) -> Decimal:
    return sum((ln.debit for ln in entry.lines.all()), Decimal(0))


def approval_required(ctx: WorkspaceContext, entry: JournalEntry) -> bool:
    policy = ledger_settings(ctx, entry.legal_entity_id)
    if policy.approval_policy == LedgerSettings.Approval.NONE:
        return False
    if policy.approval_policy == LedgerSettings.Approval.ALWAYS:
        return True
    return _total(entry) > (policy.approval_threshold or Decimal(0))


# --- reading ------------------------------------------------------------------------------------


def get_entry(
    ctx: WorkspaceContext, entity_id: UUID, entry_id: UUID, *, lock: bool = False
) -> JournalEntry:
    get_entity(ctx, entity_id, "ledger.entry.read")
    queryset = JournalEntry.objects.filter(legal_entity_id=entity_id, id=entry_id)
    if lock:
        queryset = queryset.select_for_update()
    entry: JournalEntry | None = queryset.first()
    if entry is None:
        raise NotFoundError("Journal entry not found.")
    return entry


def list_entries(  # noqa: PLR0913 - keyword-only filters
    ctx: WorkspaceContext,
    entity_id: UUID,
    *,
    status: str | None = None,
    journal: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[JournalEntry]:
    get_entity(ctx, entity_id, "ledger.entry.read")
    queryset = JournalEntry.objects.filter(legal_entity_id=entity_id).prefetch_related(
        "lines__account",
        "lines__counterparty",
        "lines__vat_code",
        "lines__dimension_tags__value",
        "lines__dimension_tags__dimension",
    )
    if status:
        queryset = queryset.filter(status=status)
    if journal:
        queryset = queryset.filter(journal__code=journal)
    if date_from:
        queryset = queryset.filter(accounting_date__gte=date_from)
    if date_to:
        queryset = queryset.filter(accounting_date__lte=date_to)
    return list(queryset.order_by("-accounting_date", "-created_at")[offset : offset + limit])


# --- drafting ------------------------------------------------------------------------------------


def _audit(
    ctx: WorkspaceContext, entry: JournalEntry, action: str, changes: dict[str, Any]
) -> None:
    audit(
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action=action,
        subject_type="journal_entry",
        subject_id=entry.id,
        entity_id=entry.legal_entity_id,
        changes=changes,
    )


def _tag_codes(line: JournalLine) -> list[str]:
    return sorted(f"{t.dimension.code}={t.value.code}" for t in line.dimension_tags.all())


def _line_snapshot(entry: JournalEntry) -> list[list[str]]:
    snapshot = []
    for ln in sorted(entry.lines.all(), key=lambda x: x.line_no):
        row = [ln.account.code, f"{ln.debit:.2f}", f"{ln.credit:.2f}", ln.memo]
        row += _tag_codes(ln)
        if ln.counterparty_id:
            row += [f"counterparty={ln.counterparty_id}", f"ref={ln.reference}"]
        if ln.vat_code_id:
            row += [f"vat={ln.vat_code_id}"]
        snapshot.append(row)
    return snapshot


def _write_lines(ctx: WorkspaceContext, entry: JournalEntry, lines: list[dict[str, Any]]) -> None:
    entry.lines.all().delete()
    created = JournalLine.objects.bulk_create(
        [
            JournalLine(
                tenant=ctx.tenant, entry=entry, **{k: v for k, v in ln.items() if k != "tags"}
            )
            for ln in lines
        ]
    )
    LineDimension.objects.bulk_create(
        [
            LineDimension(tenant=ctx.tenant, line=line, dimension=tag.dimension, value=tag.value)
            for line, ln in zip(created, lines, strict=True)
            for tag in ln["tags"]
        ]
    )


@transaction.atomic
def create_draft(  # noqa: PLR0913 - keyword-only options
    ctx: WorkspaceContext,
    entity_id: UUID,
    data: EntryInput,
    *,
    entry_type: str = JournalEntry.EntryType.STANDARD,
    reverses_entry: JournalEntry | None = None,
    related_entry: JournalEntry | None = None,
    correction_reason: str = "",
    source: str = JournalEntry.Source.MANUAL,
    mirror: bool = False,
    prepared_by: Any = None,
    batch: Any = None,
    edit_of: JournalEntry | None = None,
) -> JournalEntry:
    """``batch``: the Posted journals batch it belongs to; ``edit_of``: the posted entry this one
    (its reversal, or the corrected entry) edits (#289). ``mirror``: a reversal copying a posted
    entry's lines; its dimension values may have been deactivated since, which must not prevent
    correcting the books. ``prepared_by``: the person who prepared the source document (an
    invoice), when it is not the one creating the entry."""
    entity = get_entity(ctx, entity_id, "ledger.entry.create")
    _check_currency(entity, data.currency)
    lines = _validated_lines(entity, data.lines, mirror=mirror)
    entry = JournalEntry.objects.create(
        tenant=ctx.tenant,
        legal_entity=entity,
        journal=_journal(ctx, entity.id, data.journal_code),
        entry_type=entry_type,
        source=source,
        accounting_date=data.accounting_date,
        document_date=data.document_date,
        use_adjustment_period=data.use_adjustment_period,
        description=data.description.strip(),
        currency=entity.functional_currency,
        reverses_entry=reverses_entry,
        related_entry=related_entry,
        correction_reason=correction_reason,
        prepared_by=prepared_by or ctx.user,
        batch=batch,
        edit_of=edit_of,
    )
    _write_lines(ctx, entry, lines)
    _audit(
        ctx,
        entry,
        "ledger.entry.created",
        {
            "entry_type": entry_type,
            "accounting_date": entry.accounting_date,
            "description": entry.description,
            "lines": _line_snapshot(entry),
            "reverses_entry_id": entry.reverses_entry_id,
            "correction_reason": correction_reason,
        },
    )
    return entry


@transaction.atomic
def update_draft(
    ctx: WorkspaceContext, entity_id: UUID, entry_id: UUID, data: EntryInput
) -> JournalEntry:
    entity = get_entity(ctx, entity_id, "ledger.entry.create")
    entry = get_entry(ctx, entity_id, entry_id, lock=True)
    if entry.status not in EDITABLE:
        raise InvalidStateError(f"A {entry.status.lower()} entry cannot be edited.")
    if entry.edit_of_id:
        raise InvalidStateError(SENT_BACK_EDIT)
    if entry.entry_type == JournalEntry.EntryType.CLOSING:
        raise InvalidStateError(
            "A closing entry is generated from the ledger and cannot be edited. Void it and "
            "generate it again."
        )
    _check_currency(entity, data.currency)
    lines = _validated_lines(entity, data.lines)
    before = {
        "accounting_date": entry.accounting_date,
        "description": entry.description,
        "lines": _line_snapshot(entry),
    }
    entry.accounting_date = data.accounting_date
    entry.document_date = data.document_date
    entry.description = data.description.strip()
    entry.use_adjustment_period = data.use_adjustment_period
    entry.journal = _journal(ctx, entity.id, data.journal_code)
    entry.status = Status.DRAFT
    entry.approved_by, entry.approved_at, entry.approved_hash = None, None, ""
    entry.self_approved = False
    entry.content_hash = ""
    entry.save()
    _write_lines(ctx, entry, lines)
    _audit(
        ctx,
        entry,
        "ledger.entry.updated",
        {
            "before": before,
            "after": {
                "accounting_date": entry.accounting_date,
                "description": entry.description,
                "lines": _line_snapshot(entry),
            },
        },
    )
    return entry


def _transition(
    ctx: WorkspaceContext, entry: JournalEntry, to: str, action: str, **changes: Any
) -> None:
    before = entry.status
    entry.status = to
    entry.save()
    _audit(ctx, entry, action, {"from": before, "to": to, **changes})


@transaction.atomic
def submit(ctx: WorkspaceContext, entity_id: UUID, entry_id: UUID) -> JournalEntry:
    get_entity(ctx, entity_id, "ledger.entry.create")
    entry = get_entry(ctx, entity_id, entry_id, lock=True)
    if entry.status not in EDITABLE:
        raise InvalidStateError(f"A {entry.status.lower()} entry cannot be submitted.")
    if entry.edit_of_id and entry.status == Status.REJECTED:
        raise InvalidStateError(SENT_BACK_EDIT)
    _check_complete(entry)
    # Fail early if no period exists. Lock status is a posting-time rule, so a correction can be
    # prepared and approved while an unlock is being requested.
    if (
        period_for_date(
            entry.legal_entity_id, entry.accounting_date, adjustment=entry.use_adjustment_period
        )
        is None
    ):
        _posting_period(ctx, entry)  # raises the descriptive "no period" error
    entry.content_hash = content_hash(entry)
    entry.submitted_at = timezone.now()
    entry.rejection_reason = ""
    _transition(
        ctx, entry, Status.SUBMITTED, "ledger.entry.submitted", content_hash=entry.content_hash
    )
    return entry


SENT_BACK_EDIT = "An edit that was sent back cannot be sent again. Edit the posted entry again."


def edit_pair(entry: JournalEntry) -> list[JournalEntry]:
    """The two entries of an edit of a posted entry (#289), the reversal first, locked; just the
    entry for any other. They are approved, sent back and posted together."""
    if entry.edit_of_id is None or entry.status in (Status.VOID, Status.REJECTED):
        return [entry]
    both = list(JournalEntry.objects.select_for_update()
                .filter(legal_entity_id=entry.legal_entity_id, edit_of_id=entry.edit_of_id)
                .exclude(status__in=[Status.VOID, Status.REJECTED]))  # fmt: skip
    reversal = JournalEntry.EntryType.REVERSAL
    return sorted(both, key=lambda e: (e.entry_type != reversal, e.created_at))


@transaction.atomic
def approve(ctx: WorkspaceContext, entity_id: UUID, entry_id: UUID) -> JournalEntry:
    entry = _approve(ctx, entity_id, entry_id)
    for other in edit_pair(entry):
        if other.id != entry.id and other.status == Status.SUBMITTED:
            _approve(ctx, entity_id, other.id)
    return entry


def _approve(ctx: WorkspaceContext, entity_id: UUID, entry_id: UUID) -> JournalEntry:
    get_entity(ctx, entity_id, "ledger.entry.approve")
    entry = get_entry(ctx, entity_id, entry_id, lock=True)
    if entry.status != Status.SUBMITTED:
        raise InvalidStateError("Only submitted entries can be approved.")
    own = entry.prepared_by_id == ctx.user.id
    if own and not self_approval_allowed(ctx):
        raise SegregationOfDutiesError(
            "You prepared this entry, so someone else must approve it (segregation of duties)."
        )
    current = content_hash(entry)
    if current != entry.content_hash:
        raise ApprovalStaleError("The entry changed after it was submitted. Submit it again.")
    entry.approved_by, entry.approved_at, entry.approved_hash = ctx.user, timezone.now(), current
    entry.self_approved = own
    _transition(ctx, entry, Status.APPROVED, "ledger.entry.approved", approved_hash=current,
                self_approved=own)  # fmt: skip
    return entry


@transaction.atomic
def reject(ctx: WorkspaceContext, entity_id: UUID, entry_id: UUID, reason: str) -> JournalEntry:
    get_entity(ctx, entity_id, "ledger.entry.approve")
    entry = get_entry(ctx, entity_id, entry_id, lock=True)
    pair = edit_pair(entry)
    for other in pair:
        if other.id != entry.id and other.status in (Status.SUBMITTED, Status.APPROVED):
            _reject(ctx, other, reason)
    return _reject(ctx, entry, reason)


def _reject(ctx: WorkspaceContext, entry: JournalEntry, reason: str) -> JournalEntry:
    if entry.status not in (Status.SUBMITTED, Status.APPROVED):
        raise InvalidStateError("Only submitted or approved entries can be rejected.")
    entry.rejection_reason = reason.strip()
    entry.approved_by, entry.approved_at, entry.approved_hash = None, None, ""
    entry.self_approved = False
    _transition(ctx, entry, Status.REJECTED, "ledger.entry.rejected", reason=entry.rejection_reason)
    return entry


@transaction.atomic
def void(ctx: WorkspaceContext, entity_id: UUID, entry_id: UUID) -> JournalEntry:
    get_entity(ctx, entity_id, "ledger.entry.create")
    entry = get_entry(ctx, entity_id, entry_id, lock=True)
    if entry.status not in EDITABLE:
        raise InvalidStateError(
            "Only draft or rejected entries can be voided; posted entries are reversed."
        )
    _transition(ctx, entry, Status.VOID, "ledger.entry.voided")
    return entry


# --- posting -------------------------------------------------------------------------------------


def _posting_period(ctx: WorkspaceContext, entry: JournalEntry) -> Period:
    period = period_for_date(
        entry.legal_entity_id, entry.accounting_date, adjustment=entry.use_adjustment_period
    )
    if period is None:
        raise NoPeriodError(
            f"There is no {'adjustment ' if entry.use_adjustment_period else ''}period for "
            f"{entry.accounting_date}. Create the fiscal year first.",
            field_errors={"accounting_date": ["no period"]},
        )
    year = period.fiscal_year
    if year.status == FiscalYear.Status.CLOSED and not _reopens(entry, year):
        raise FiscalYearClosedError(
            f"Fiscal year {year.name} is closed. Re-open it (which reverses its closing entry) "
            "before posting into it."
        )
    if period.status == Period.Status.LOCKED:
        from .corrections import active_unlock  # noqa: PLC0415 - avoids an import cycle

        unlock = active_unlock(period)
        if unlock is None:
            raise PeriodLockedError(
                f"Period {period.number} of {period.fiscal_year.name} is locked. "
                "Request an unlock, which needs two approvers."
            )
        entry.unlock_request_id = unlock.id
    if period.status == Period.Status.SOFT_CLOSED and not ctx.can(
        "ledger.period.post_soft_closed", entry.legal_entity_id
    ):
        raise PeriodSoftClosedError(
            f"Period {period.number} of {period.fiscal_year.name} is soft-closed. Ask someone "
            "with permission to post into soft-closed periods."
        )
    return period


def _reopens(entry: JournalEntry, year: FiscalYear) -> bool:
    """The reversal of the year's closing entry, the only posting a closed year accepts."""
    if entry.entry_type != JournalEntry.EntryType.REVERSAL or entry.reverses_entry_id is None:
        return False
    return JournalEntry.objects.filter(
        id=entry.reverses_entry_id,
        entry_type=JournalEntry.EntryType.CLOSING,
        fiscal_year_id=year.id,
    ).exists()


def _next_number(ctx: WorkspaceContext, entry: JournalEntry, period: Period) -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO ledger_entry_sequence "
            "(id, tenant_id, created_at, journal_id, fiscal_year_id, last_no) "
            "VALUES (gen_random_uuid(), %s, now(), %s, %s, 0) "
            "ON CONFLICT (journal_id, fiscal_year_id) DO NOTHING",
            [ctx.tenant.id, entry.journal_id, period.fiscal_year_id],
        )
    sequence = EntrySequence.objects.select_for_update().get(
        journal_id=entry.journal_id, fiscal_year_id=period.fiscal_year_id
    )
    sequence.last_no += 1
    sequence.save(update_fields=["last_no"])
    return sequence.last_no


def _next_posting_seq(ctx: WorkspaceContext) -> int:
    with connection.cursor() as cursor:
        cursor.execute(
            "INSERT INTO ledger_posting_counter (tenant_id, last_seq) VALUES (%s, 0) "
            "ON CONFLICT (tenant_id) DO NOTHING",
            [ctx.tenant.id],
        )
    counter = PostingCounter.objects.select_for_update().get(tenant_id=ctx.tenant.id)
    counter.last_seq += 1
    counter.save(update_fields=["last_seq"])
    return counter.last_seq


@transaction.atomic
def post(ctx: WorkspaceContext, entity_id: UUID, entry_id: UUID) -> JournalEntry:
    """Post an entry: validate, number gaplessly, stamp the watermark, update balances. The two
    entries of an edit are posted together, the reversal first."""
    get_entity(ctx, entity_id, "ledger.entry.post")
    entry = get_entry(ctx, entity_id, entry_id, lock=True)
    pair = edit_pair(entry)
    if len(pair) == 1:
        return _post(ctx, entity_id, entry_id)
    posted = [_post(ctx, entity_id, e.id) for e in pair if e.status != Status.POSTED]
    return next((e for e in posted if e.id == entry.id), entry)


def _post(ctx: WorkspaceContext, entity_id: UUID, entry_id: UUID) -> JournalEntry:
    entry = get_entry(ctx, entity_id, entry_id, lock=True)
    if entry.status == Status.APPROVED:
        if content_hash(entry) != entry.approved_hash:
            raise ApprovalStaleError("The entry changed after it was approved. Submit it again.")
    elif entry.status in (Status.DRAFT, Status.SUBMITTED, Status.REJECTED):
        if entry.status == Status.REJECTED:
            raise InvalidStateError("A rejected entry must be corrected and submitted again.")
        if approval_required(ctx, entry):
            raise ApprovalRequiredError(
                "This entry must be approved by someone else before posting."
            )
    else:
        raise InvalidStateError(f"A {entry.status.lower()} entry cannot be posted.")

    _check_complete(entry)
    from . import closing  # noqa: PLC0415 - closing builds on this module

    closing.verify_before_posting(entry)
    period = _posting_period(ctx, entry)
    entry.period = period
    entry.fiscal_year = period.fiscal_year
    entry.posted_in_soft_closed = period.status == Period.Status.SOFT_CLOSED
    entry.entry_no = _next_number(ctx, entry, period)
    entry.posting_seq = _next_posting_seq(ctx)
    entry.content_hash = content_hash(entry)
    entry.posted_by, entry.posted_at = ctx.user, timezone.now()
    previous = entry.status
    entry.status = Status.POSTED
    try:
        with transaction.atomic():
            entry.save()
    except IntegrityError as exc:
        # Our guard messages contain no personal data; surface the first line to the user.
        reason = str(exc).splitlines()[0] if str(exc) else "integrity rule"
        raise PostingRejectedByDatabaseError(
            f"Nothing was posted: {reason}. Check the period and try again."
        ) from None
    from .balances import apply_posting  # noqa: PLC0415 - avoids an import cycle
    from .corrections import link_reversal  # noqa: PLC0415

    if entry.reverses_entry_id:
        link_reversal(entry)
    apply_posting(entry)
    closing.after_posting(ctx, entry)
    _audit(
        ctx,
        entry,
        "ledger.entry.posted",
        {
            "from": previous,
            "entry_no": entry.entry_no,
            "posting_seq": entry.posting_seq,
            "period_id": period.id,
            "content_hash": entry.content_hash,
            "soft_closed": entry.posted_in_soft_closed,
            "unlock_request_id": entry.unlock_request_id,
            "reverses_entry_id": entry.reverses_entry_id,
        },
    )
    return entry
