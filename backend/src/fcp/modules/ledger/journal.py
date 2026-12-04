"""The general journal (#263): one line is one whole entry, entered quickly and sent together.

A person keeps their own draft lines for a legal entity (``JournalDraftLine``). Each line has an
account and a balancing account, which can also be a customer or a supplier, an optional VAT
code and one typed figure: the amount including VAT, or the net amount.

- **Sign:** a positive amount debits the account and credits the balancing account; a negative
  amount does the opposite.
- **VAT:** from the code's rate on the line's date (with the entity's corrections). Typing the
  amount gives net = amount / (1 + rate) and VAT = amount - net; typing the net gives
  VAT = net x rate and amount = net + VAT; each rounded half up to the cent, so the line always
  balances. A code without a rate (exempt, zero-rated, outside the scope) gives no VAT, but the
  code is still recorded for the VAT return.
- **Which side carries the VAT:** the income or expense account if one side is one; otherwise
  the side that is not a customer or supplier (an asset bought, say). The VAT goes to the output
  VAT account for income and to the input VAT account otherwise, on the same side as the net.

**Journals (tabs, #275):** lines are kept per journal: Purchases (PJ), Sales (SJ), Bank (BJ) and
General (GJ), and any journal added by hand. A journal numbers its own entries (PJ-1, SJ-1), so
entries are found by journal later. Lines of one journal are saved until the work is done and
then sent together.

Sending turns every line into a normal journal entry through ``entries.create_draft`` and submits
it, in one transaction: if one line fails, nothing is sent and every problem is reported against
its line. The draft lines are then removed. Entries keep every ledger rule (balance, periods,
approval, audit); this module only builds them.
"""

import re
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from django.apps import apps
from django.db import transaction
from django.db.models import Count
from django.utils import timezone

from fcp.core.errors import ConflictError, DomainError, NotFoundError, ValidationFailedError
from fcp.modules.audit_log.api import record as audit
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from . import entries
from .models import Account, Journal, JournalDraftLine, JournalEntry, JournalLine, VatCode
from .vat_corrections import Overlay

CENT = Decimal("0.01")
MAX_LINES = 500
Kind = JournalDraftLine.Kind
Typed = JournalDraftLine.Typed
# Codes the journal cannot express on one line: a reverse charge books VAT on both sides, import
# VAT is paid at customs, and a settlement moves VAT between accounts. Use New entry for those.
NOT_IN_JOURNAL_TREATMENTS = {"REVERSE_CHARGE", "SETTLEMENT"}
NOT_IN_JOURNAL_CATEGORIES = {"IMPORT"}
CONTROL_OF = {Kind.CUSTOMER: Account.Control.RECEIVABLE, Kind.SUPPLIER: Account.Control.PAYABLE}
PARTY_KINDS = {Kind.CUSTOMER: ("CUSTOMER", "BOTH"), Kind.SUPPLIER: ("SUPPLIER", "BOTH")}


@dataclass(frozen=True)
class DraftInput:
    accounting_date: date | None = None
    document_no: str = ""
    external_document_no: str = ""
    description: str = ""
    account_kind: str = ""
    account_ref: UUID | None = None
    balancing_kind: str = ""
    balancing_ref: UUID | None = None
    vat_code_id: str = ""
    typed: str = Typed.AMOUNT
    value: Decimal | None = None


@dataclass(frozen=True)
class Figures:
    amount: Decimal
    net: Decimal
    vat: Decimal


def split(value: Decimal, typed: str, rate: Decimal | None) -> Figures:
    """The amount, net and VAT of a line from its typed figure (signed, rounded to the cent)."""
    value = value.quantize(CENT, ROUND_HALF_UP)
    sign = -1 if value < 0 else 1
    typed_abs = abs(value)
    if not rate:
        return Figures(value, value, Decimal("0.00"))
    if typed == Typed.NET:
        vat = (typed_abs * rate).quantize(CENT, ROUND_HALF_UP)
        net = typed_abs
        gross = net + vat
    else:
        net = (typed_abs / (1 + rate)).quantize(CENT, ROUND_HALF_UP)
        gross = typed_abs
        vat = gross - net
    return Figures(sign * gross, sign * net, sign * vat)


def _invalid(errors: dict[str, list[str]], messages: list[str]) -> ValidationFailedError:
    return ValidationFailedError(" ".join(messages[:3]) + (" …" if len(messages) > 3 else ""),
                                 field_errors=errors)  # fmt: skip


class _Rates:
    """VAT codes of the entity's jurisdiction, as corrected on a date; read once per call."""

    def __init__(self, entity: Any) -> None:
        self.codes = {v.id: v for v in VatCode.objects.filter(jurisdiction=entity.jurisdiction)}
        self.overlay = Overlay(entity.id)

    def code(self, code_id: str, day: date) -> VatCode | None:
        found = self.codes.get(code_id)
        return self.overlay.apply(found, day)[0] if found else None

    def figures(self, line: JournalDraftLine) -> Figures | None:
        if line.value is None:
            return None
        rate = None
        if line.vat_code_id:
            code = self.code(line.vat_code_id, line.accounting_date or timezone.localdate())
            rate = code.rate if code else None
        return split(line.value, line.typed, rate)


@dataclass(frozen=True)
class DraftView:
    line: JournalDraftLine
    figures: Figures | None


# --- journals (tabs) ----------------------------------------------------------------------------

CODE = re.compile(r"^[A-Z][A-Z0-9]{1,9}$")
MANAGE = "ledger.settings.manage"


@dataclass(frozen=True)
class JournalTab:
    code: str
    name: str
    standard: bool  # one every entity has; it cannot be removed
    lines: int  # your draft lines in it


def _tab(ctx: WorkspaceContext, entity_id: UUID, code: str) -> Journal:
    try:
        return entries._journal(ctx, entity_id, code)
    except DomainError as exc:
        raise NotFoundError(f"There is no journal {code}.") from exc


def journals(ctx: WorkspaceContext, entity_id: UUID) -> list[JournalTab]:
    """The entity's journals, the standard ones first, with your draft lines in each."""
    entity = get_entity(ctx, entity_id, "ledger.entry.create")
    for code in entries.DEFAULT_JOURNALS:
        _tab(ctx, entity.id, code)
    counts = dict(JournalDraftLine.objects.filter(legal_entity=entity, user=ctx.user)
                  .values_list("journal_code").annotate(n=Count("id")))  # fmt: skip
    order = list(entries.DEFAULT_JOURNALS)
    found = sorted(
        Journal.objects.filter(legal_entity=entity),
        key=lambda j: (order.index(j.code) if j.code in order else len(order), j.code),
    )
    return [JournalTab(j.code, j.name, j.code in order, counts.get(j.code, 0)) for j in found]


def _audit_journal(ctx: WorkspaceContext, entity: Any, action: str, **changes: Any) -> None:
    audit(tenant_id=ctx.tenant.id, actor_user_id=ctx.user.id, action=f"ledger.journal.{action}",
          subject_type="legal_entity", subject_id=entity.id, entity_id=entity.id,
          changes=changes)  # fmt: skip


def _name(name: str) -> str:
    name = name.strip()
    if not name or len(name) > 100:
        raise ValidationFailedError("Give the journal a name (at most 100 characters).",
                                    field_errors={"name": ["required"]})  # fmt: skip
    return name


@transaction.atomic
def add_journal(ctx: WorkspaceContext, entity_id: UUID, code: str, name: str) -> JournalTab:
    """A journal added by hand: a short code (2 to 10 capital letters or digits) and a name."""
    entity = get_entity(ctx, entity_id, MANAGE)
    code = code.strip().upper()
    if not CODE.match(code):
        raise ValidationFailedError(
            "The code is 2 to 10 capital letters or digits, starting with a letter (e.g. CASH).",
            field_errors={"code": ["invalid"]},
        )
    if Journal.objects.filter(legal_entity=entity, code=code).exists():
        raise ConflictError(f"There is already a journal {code}.")
    Journal.objects.create(tenant=ctx.tenant, legal_entity=entity, code=code, name=_name(name))
    _audit_journal(ctx, entity, "added", code=code, name=name.strip())
    return JournalTab(code, name.strip(), code in entries.DEFAULT_JOURNALS, 0)


@transaction.atomic
def rename_journal(ctx: WorkspaceContext, entity_id: UUID, code: str, name: str) -> JournalTab:
    entity = get_entity(ctx, entity_id, MANAGE)
    found = _tab(ctx, entity.id, code)
    before, found.name = found.name, _name(name)
    found.save(update_fields=["name"])
    _audit_journal(ctx, entity, "renamed", code=code, before=before, after=found.name)
    lines = JournalDraftLine.objects.filter(legal_entity=entity, user=ctx.user,
                                            journal_code=code).count()  # fmt: skip
    return JournalTab(code, found.name, code in entries.DEFAULT_JOURNALS, lines)


@transaction.atomic
def remove_journal(ctx: WorkspaceContext, entity_id: UUID, code: str) -> None:
    """Remove a journal added by hand that has no entries and no draft lines (anyone's)."""
    entity = get_entity(ctx, entity_id, MANAGE)
    found = _tab(ctx, entity.id, code)
    if code in entries.DEFAULT_JOURNALS:
        raise ConflictError("The standard journals cannot be removed.")
    if JournalEntry.objects.filter(journal=found).exists():
        raise ConflictError("The journal has entries, so it is kept; rename it instead.")
    if JournalDraftLine.objects.filter(legal_entity=entity, journal_code=code).exists():
        raise ConflictError("The journal still has lines not sent; send or delete them first.")
    found.delete()
    _audit_journal(ctx, entity, "removed", code=code)


# --- suggestions while typing (#287) ------------------------------------------------------------

SUGGEST_WINDOW = 3000  # the latest lines looked at
SUGGEST_MAX = 300


@dataclass(frozen=True)
class Suggestions:
    descriptions: list[str]
    external: list[tuple[str, UUID | None]]  # (number, customer or supplier)


def _ranked(values: list[Any]) -> list[Any]:
    """Distinct values, the most used first, then the most recent (``values`` is newest first)."""
    seen: dict[Any, list[int]] = {}
    for i, v in enumerate(values):
        if v in seen:
            seen[v][0] += 1
        else:
            seen[v] = [1, i]
    return [v for v, _ in sorted(seen.items(), key=lambda kv: (-kv[1][0], kv[1][1]))][:SUGGEST_MAX]


def suggestions(ctx: WorkspaceContext, entity_id: UUID) -> Suggestions:
    """Descriptions and other parties' document numbers used before in this entity, to suggest
    while typing a journal line. Only this entity's own lines (row-level security keeps tenants
    apart as well)."""
    entity = get_entity(ctx, entity_id, "ledger.entry.create")
    lines = JournalLine.objects.filter(entry__legal_entity=entity).order_by(
        "-entry__accounting_date", "-entry__created_at", "line_no"
    )
    drafts = list(JournalDraftLine.objects.filter(legal_entity=entity, user=ctx.user)
                  .exclude(description="").values_list("description", flat=True))  # fmt: skip
    memos = list(lines.exclude(memo="").values_list("memo", flat=True)[:SUGGEST_WINDOW])
    numbered = lines.exclude(external_document_no="")
    external = list(
        numbered.values_list("external_document_no", "counterparty_id")[:SUGGEST_WINDOW]
    )
    return Suggestions(_ranked(drafts + memos), _ranked(external))


# --- draft lines --------------------------------------------------------------------------------


def drafts(ctx: WorkspaceContext, entity_id: UUID, journal: str = "GJ") -> list[DraftView]:
    """Your draft lines in one journal of this entity, in order, with their figures worked out."""
    entity = get_entity(ctx, entity_id, "ledger.entry.create")
    _tab(ctx, entity.id, journal)
    rates = _Rates(entity)
    rows = JournalDraftLine.objects.filter(
        legal_entity=entity, user=ctx.user, journal_code=journal
    ).order_by("position")
    return [DraftView(r, rates.figures(r)) for r in rows]


@transaction.atomic
def save(
    ctx: WorkspaceContext, entity_id: UUID, lines: list[DraftInput], journal: str = "GJ"
) -> list[DraftView]:
    """Replace your draft lines in one journal with ``lines`` (an empty list clears them). Nothing
    is checked beyond the shape here: unfinished lines can be kept; ``send`` checks everything."""
    entity = get_entity(ctx, entity_id, "ledger.entry.create")
    _tab(ctx, entity.id, journal)
    if len(lines) > MAX_LINES:
        raise ValidationFailedError(f"A journal holds at most {MAX_LINES} lines; send some first.")
    for i, ln in enumerate(lines):
        if ln.typed not in Typed.values:
            raise ValidationFailedError("Choose the amount or the net.",
                                        field_errors={f"lines.{i}.typed": ["invalid"]})  # fmt: skip
        for side, kind in (("account_kind", ln.account_kind),
                           ("balancing_kind", ln.balancing_kind)):  # fmt: skip
            if kind not in Kind.values:
                errors = {f"lines.{i}.{side}": ["invalid"]}
                raise ValidationFailedError("Unknown kind of account.", field_errors=errors)
    JournalDraftLine.objects.filter(legal_entity=entity, user=ctx.user,
                                    journal_code=journal).delete()  # fmt: skip
    JournalDraftLine.objects.bulk_create([
        JournalDraftLine(
            tenant=ctx.tenant, legal_entity=entity, user=ctx.user, journal_code=journal,
            position=i,
            accounting_date=ln.accounting_date, document_no=ln.document_no.strip()[:50],
            external_document_no=ln.external_document_no.strip()[:35],
            description=ln.description.strip()[:500],
            account_kind=ln.account_kind, account_ref=ln.account_ref if ln.account_kind else None,
            balancing_kind=ln.balancing_kind,
            balancing_ref=ln.balancing_ref if ln.balancing_kind else None,
            vat_code_id=ln.vat_code_id or "", typed=ln.typed,
            value=ln.value.quantize(CENT, ROUND_HALF_UP) if ln.value is not None else None,
        )
        for i, ln in enumerate(lines)
    ])  # fmt: skip
    return drafts(ctx, entity_id, journal)


# --- sending ----------------------------------------------------------------------------------


class _Book:
    """The entity's accounts and parties, read once, to turn draft lines into entry lines."""

    def __init__(self, entity: Any) -> None:
        self.accounts = {a.id: a for a in Account.objects.filter(legal_entity=entity)}
        usable = sorted((a for a in self.accounts.values()
                         if a.is_postable and a.status == Account.Status.ACTIVE),
                        key=lambda a: a.code)  # fmt: skip
        self.control = {c: next((a for a in usable if a.control_type == c), None)
                        for c in (Account.Control.RECEIVABLE, Account.Control.PAYABLE)}  # fmt: skip
        self.vat_account = {r: next((a for a in usable if a.vat_role == r), None)
                            for r in (Account.VatRole.INPUT, Account.VatRole.OUTPUT)}  # fmt: skip
        party = apps.get_model("registers", "Counterparty")
        self.parties = {p.id: p for p in party.objects.filter(legal_entity=entity)}
        bank = apps.get_model("banking", "BankAccount")
        self.banks = {b.id: b for b in bank.objects.filter(legal_entity=entity)}

    def side(  # noqa: PLR0911 - one plain reason per case
        self, kind: str, ref: UUID | None
    ) -> tuple[Account | None, UUID | None, str]:
        """(account, counterparty, problem) for one side of a line."""
        if not kind or ref is None:
            return None, None, "choose an account"
        if kind == Kind.ACCOUNT:
            account = self.accounts.get(ref)
            if account is None:
                return None, None, "the account does not exist"
            if account.control_type:
                return None, None, (f"{account.code} is for customers or suppliers: choose the "
                                    "customer or supplier instead")  # fmt: skip
            if account.vat_role:
                return None, None, (f"{account.code} is a VAT account: choose a VAT code on the "
                                    "line instead")  # fmt: skip
            return account, None, ""
        if kind == Kind.BANK:
            found = self.banks.get(ref)
            if found is None or found.status != "ACTIVE":
                return None, None, "choose a bank account registered on the Bank screen"
            ledger_account = self.accounts.get(found.ledger_account_id)
            if ledger_account is None:
                return None, None, "the bank account's ledger account does not exist"
            return ledger_account, None, ""
        party = self.parties.get(ref)
        if party is None or party.kind not in PARTY_KINDS[Kind(kind)]:
            return None, None, f"the {kind.lower()} does not exist"
        control = self.control[CONTROL_OF[Kind(kind)]]
        if control is None:
            return None, None, (f"there is no {CONTROL_OF[Kind(kind)].lower()} account in the "
                                "chart")  # fmt: skip
        return control, party.id, ""


def _pnl(account: Account) -> bool:
    return account.type in (Account.Type.INCOME, Account.Type.EXPENSE)


def _vat_on_main(main: Account, main_party: UUID | None, bal: Account,
                 bal_party: UUID | None) -> bool | None:  # fmt: skip
    """Whether the VAT split goes on the account side (True) or the balancing side (False): the
    income or expense side first, then a side that is not a customer or supplier."""
    if _pnl(main):
        return True
    if _pnl(bal):
        return False
    if main_party is None:
        return True
    if bal_party is None:
        return False
    return None


def _entry_lines(  # noqa: PLR0912 - the checks of one line, in reading order
    line: JournalDraftLine, book: _Book, rates: _Rates, problems: list[str]
) -> list[entries.LineInput]:
    """The entry lines of one draft line; problems are added in plain words."""
    main, main_party, problem = book.side(line.account_kind, line.account_ref)
    if problem:
        problems.append(f"account: {problem}")
    bal, bal_party, problem = book.side(line.balancing_kind, line.balancing_ref)
    if problem:
        problems.append(f"balancing account: {problem}")
    if line.accounting_date is None:
        problems.append("enter the date")
    if line.value is None or line.value == 0:
        problems.append("enter an amount")
    code = None
    if line.vat_code_id:
        code = rates.code(line.vat_code_id, line.accounting_date or timezone.localdate())
        if code is None:
            problems.append("the VAT code does not exist")
        elif (code.treatment in NOT_IN_JOURNAL_TREATMENTS
              or code.category in NOT_IN_JOURNAL_CATEGORIES):  # fmt: skip
            problems.append(f"VAT code {code.code} needs New entry (it books VAT on both sides "
                            "or at customs)")  # fmt: skip
    if main is not None and bal is not None and main.id == bal.id and main_party == bal_party:
        problems.append("the account and the balancing account are the same")
    if problems or main is None or bal is None or line.value is None:
        return []
    figures = split(line.value, line.typed, code.rate if code else None)
    on_main = _vat_on_main(main, main_party, bal, bal_party)
    if on_main is None:
        if code is not None:
            problems.append("a VAT code needs an income, expense or other account on one side, "
                            "not a customer or supplier on both")  # fmt: skip
            return []
        on_main = True
    vat_side = main if on_main else bal
    vat_account = book.vat_account[Account.VatRole.OUTPUT if vat_side.type == Account.Type.INCOME
                                   else Account.VatRole.INPUT]  # fmt: skip
    if figures.vat and vat_account is None:
        problems.append("there is no VAT account in the chart")
        return []
    code_id = line.vat_code_id or None
    ref, memo = line.document_no, line.description[:300]
    external = line.external_document_no

    def put(account: Account, amount: Decimal, debit: bool, party: UUID | None = None,
            vat: str | None = None) -> entries.LineInput:  # fmt: skip
        text = f"{amount:.2f}"
        return entries.LineInput(account_id=account.id, debit=text if debit else "0",
                                 credit="0" if debit else text, memo=memo, counterparty_id=party,
                                 reference=ref, vat_code_id=vat,
                                 external_document_no=external)  # fmt: skip

    positive = figures.amount > 0
    gross, net, vat = abs(figures.amount), abs(figures.net), abs(figures.vat)
    if on_main:
        result = [put(main, net, positive, main_party, code_id)]
        if vat:
            assert vat_account is not None  # noqa: S101 - checked above
            result.append(put(vat_account, vat, positive, vat=code_id))
        result.append(put(bal, gross, not positive, bal_party))
    else:
        result = [put(main, gross, positive, main_party), put(bal, net, not positive, bal_party,
                                                              code_id)]  # fmt: skip
        if vat:
            assert vat_account is not None  # noqa: S101 - checked above
            result.append(put(vat_account, vat, not positive, vat=code_id))
    return result


@dataclass(frozen=True)
class Sent:
    entry_id: UUID
    accounting_date: date
    description: str
    amount: Decimal


@transaction.atomic
def send(ctx: WorkspaceContext, entity_id: UUID, journal: str = "GJ") -> list[Sent]:
    """Turn every draft line of one journal into an entry of that journal and submit it for
    approval, all or nothing."""
    entity = get_entity(ctx, entity_id, "ledger.entry.create")
    _tab(ctx, entity.id, journal)
    rows = list(JournalDraftLine.objects.select_for_update()
                .filter(legal_entity=entity, user=ctx.user, journal_code=journal)
                .order_by("position"))  # fmt: skip
    if not rows:
        raise ValidationFailedError("The journal has no lines to send.")
    book, rates = _Book(entity), _Rates(entity)
    built: list[tuple[JournalDraftLine, list[entries.LineInput]]] = []
    errors: dict[str, list[str]] = {}
    messages: list[str] = []
    for i, row in enumerate(rows):
        problems: list[str] = []
        lines = _entry_lines(row, book, rates, problems)
        if problems:
            errors[f"lines.{i}"] = problems
            messages.append(f"Line {i + 1}: {'; '.join(problems)}.")
        built.append((row, lines))
    if errors:
        raise _invalid(errors, messages)
    sent: list[Sent] = []
    for i, (row, lines) in enumerate(built):
        assert row.accounting_date is not None  # noqa: S101 - checked in _entry_lines
        description = " · ".join(p for p in (row.document_no, row.description) if p) or "Journal"
        try:
            data = entries.EntryInput(accounting_date=row.accounting_date,
                                      description=description[:500], journal_code=journal,
                                      lines=lines)  # fmt: skip
            entry = entries.create_draft(ctx, entity.id, data)
            entries.submit(ctx, entity.id, entry.id)
        except DomainError as exc:
            errors = {f"lines.{i}": [str(exc)]}
            raise ValidationFailedError(f"Line {i + 1}: {exc}", field_errors=errors) from exc
        sent.append(Sent(entry.id, row.accounting_date, entry.description,
                         sum((Decimal(ln.debit) for ln in lines), Decimal(0))))  # fmt: skip
    JournalDraftLine.objects.filter(id__in=[r.id for r in rows]).delete()
    audit(tenant_id=ctx.tenant.id, actor_user_id=ctx.user.id, action="ledger.journal.sent",
          subject_type="legal_entity", subject_id=entity.id, entity_id=entity.id,
          changes={"journal": journal, "entries": [str(s.entry_id) for s in sent]})  # fmt: skip
    return sent
