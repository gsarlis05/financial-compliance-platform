"""The ledgers (#292): customer, vendor, bank account, VAT entries and fixed asset, for a period or
for one posting of Posted journals, to view, print or export (``fcp.core.export.book``).

- **Customer / vendor**: the lines on receivable / payable control accounts, one block per
  customer or vendor, with its opening balance, every posted line (document no., external no.,
  due date) and a running balance.
- **Bank account**: the lines on each registered bank account's ledger account, money in and out
  with a running balance; then the bank statement lines of the period not yet in the books
  (unmatched), apart.
- **VAT entries**: per VAT code, each posted entry's VAT base and VAT, with its tax point, the
  customer or vendor and whether it is a sale, a purchase or a reverse charge.
- **Fixed asset**: per asset, its acquisition, every posted depreciation and its disposal, with the
  book value after each.

Posted entries only, as in every report. Other modules' rows (bank accounts, statement lines,
counterparties, assets) are read through the app registry, so the ledger imports no module;
row-level security keeps each tenant to its own. With ``entry_ids`` (one posting), only those
entries' lines are shown, without opening or closing balances.
"""

import json
from collections import defaultdict
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from importlib import resources
from typing import Any, Literal
from uuid import UUID

from django.apps import apps
from django.db import connection

from fcp.core.errors import ValidationFailedError
from fcp.core.export.book import Block, Book, Cell, Column, Lang, Section
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .models import Account, JournalEntry, VatCode

ZERO = Decimal(0)
MAX_LINES = 100_000
Kind = Literal["customer", "vendor", "bank", "vat", "fixed-asset"]
KINDS: tuple[Kind, ...] = ("customer", "vendor", "bank", "vat", "fixed-asset")

T: dict[str, dict[str, str]] = json.loads(
    resources.files(__package__).joinpath("subledgers_text.json").read_text(encoding="utf-8")
)


@dataclass(frozen=True)
class Scope:
    """What a ledger is for: the period, optionally one subject (a customer, a bank account, a VAT
    code, an asset) and optionally one posting's entries."""

    date_from: date
    date_to: date
    subject_id: str | None = None
    entry_ids: frozenset[UUID] | None = None
    posting_label: str = ""

    @property
    def whole_period(self) -> bool:
        return self.entry_ids is None


def build(ctx: WorkspaceContext, entity_id: UUID, kind: Kind, scope: Scope, lang: Lang) -> Book:
    entity = get_entity(ctx, entity_id, "reports.read")
    if scope.date_to < scope.date_from:
        raise ValidationFailedError("The end of the period is before its start.",
                                    field_errors={"date_to": ["before date_from"]})  # fmt: skip
    builder: dict[Kind, Callable[[Any, Scope, Lang], tuple[list[Column], list[Section], str]]] = {
        "customer": lambda e, s, la: _party(e, s, la, Account.Control.RECEIVABLE),
        "vendor": lambda e, s, la: _party(e, s, la, Account.Control.PAYABLE),
        "bank": _bank,
        "vat": _vat,
        "fixed-asset": _assets,
    }
    columns, sections, subject = builder[kind](entity, scope, lang)
    t = T[lang]
    parts = [subject] if subject else []
    if scope.posting_label:
        parts.append(f"{t['posting']} {scope.posting_label}")
    return Book(entity.legal_name, t[kind], scope.date_from, scope.date_to, columns, sections,
                " · ".join(parts))  # fmt: skip


# --- reading lines -------------------------------------------------------------------------------

LINE_SQL = (
    "SELECT l.account_id, l.counterparty_id, e.id, j.code, e.entry_no, e.accounting_date, "
    "e.description, l.reference, l.external_document_no, l.memo, l.due_date, l.debit, l.credit, "
    "l.vat_code_id, l.tax_point, a.vat_role "
    "FROM ledger_journal_line l JOIN ledger_journal_entry e ON e.id = l.entry_id "
    "JOIN ledger_journal j ON j.id = e.journal_id JOIN ledger_account a ON a.id = l.account_id "
    "WHERE e.legal_entity_id = %s AND e.status = 'POSTED' "
)


@dataclass(frozen=True)
class _Line:
    account_id: UUID
    counterparty_id: UUID | None
    entry_id: UUID
    entry_ref: str
    day: date
    entry_description: str
    reference: str
    external: str
    memo: str
    due: date | None
    debit: Decimal
    credit: Decimal
    vat_code_id: str | None
    tax_point: date | None
    vat_role: str

    @property
    def description(self) -> str:
        return self.memo or self.entry_description


def _lines(entity: Any, scope: Scope, where: str, params: list[Any]) -> list[_Line]:
    sql = LINE_SQL + where
    args: list[Any] = [entity.id, *params]
    if scope.entry_ids is not None:
        if not scope.entry_ids:
            return []
        sql += " AND e.id = ANY(%s)"
        args.append(list(scope.entry_ids))
    else:
        sql += " AND e.accounting_date BETWEEN %s AND %s"
        args += [scope.date_from, scope.date_to]
    with connection.cursor() as cursor:
        cursor.execute(f"SELECT count(*) FROM ({sql}) counted", args)  # noqa: S608 - fixed SQL
        counted = cursor.fetchone()
        if counted and counted[0] > MAX_LINES:
            raise ValidationFailedError(
                f"The period has {counted[0]:,} lines; choose a shorter period or one "
                f"subject (at most {MAX_LINES:,} lines)."
            )
        cursor.execute(sql + " ORDER BY e.accounting_date, e.posting_seq, l.line_no", args)
        rows = cursor.fetchall()
    return [_Line(r[0], r[1], r[2], f"{r[3]}-{r[4]}", r[5], r[6], r[7], r[8], r[9], r[10],
                  r[11], r[12], r[13], r[14], r[15] or "") for r in rows]  # fmt: skip


def _openings(
    entity: Any, scope: Scope, key: str, where: str, params: list[Any]
) -> dict[Any, Decimal]:
    """Balances before the period (debit-positive), by ``key`` (a column of the line)."""
    if not scope.whole_period:
        return {}
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT l.{key}, coalesce(sum(l.debit - l.credit), 0) "  # noqa: S608 - fixed column
            "FROM ledger_journal_line l JOIN ledger_journal_entry e ON e.id = l.entry_id "
            "JOIN ledger_account a ON a.id = l.account_id "
            "WHERE e.legal_entity_id = %s AND e.status = 'POSTED' AND e.accounting_date < %s "
            f"{where} "
            f"GROUP BY l.{key}",
            [entity.id, scope.date_from, *params],
        )
        return {row[0]: row[1] for row in cursor.fetchall()}


def _running(
    heading: str,
    opening: Decimal,
    lines: Iterable[_Line],
    row: Callable[[_Line, Decimal], list[Cell]],
    totals: dict[int, Callable[[_Line], Decimal]],
    whole_period: bool,
) -> Block:
    balance, rows, sums = opening, [], dict.fromkeys(totals, ZERO)
    for ln in lines:
        balance += ln.debit - ln.credit
        rows.append(row(ln, balance))
        for index, pick in totals.items():
            sums[index] += pick(ln)
    return Block(heading, rows, sums, opening if whole_period else None,
                 balance if whole_period else None)  # fmt: skip


# --- customer and vendor -------------------------------------------------------------------------


def _party(
    entity: Any, scope: Scope, lang: Lang, control: str
) -> tuple[list[Column], list[Section], str]:
    t = T[lang]
    columns = [Column(t["date"], "date", 18), Column(t["entry"], "text", 18),
               Column(t["document"], "text", 24), Column(t["external"], "text", 24),
               Column(t["description"], "text", 70), Column(t["due"], "date", 18),
               Column(t["debit"], "amount", 24), Column(t["credit"], "amount", 24),
               Column(t["balance"], "balance", 28)]  # fmt: skip
    where = " AND a.control_type = %s"
    params: list[Any] = [control]
    if scope.subject_id:
        where += " AND l.counterparty_id = %s"
        params.append(_uuid(scope.subject_id))
    openings = _openings(entity, scope, "counterparty_id", where, params)
    by_party: dict[UUID | None, list[_Line]] = defaultdict(list)
    for ln in _lines(entity, scope, where, params):
        by_party[ln.counterparty_id].append(ln)
    parties = _counterparties(set(by_party) | set(openings))
    blocks = []
    for party_id in sorted(set(by_party) | {k for k, v in openings.items() if v},
                           key=lambda p: parties.get(p, ("", ""))):  # fmt: skip
        code, name = parties.get(party_id, ("—", ""))
        blocks.append(_running(
            f"{code} · {name}", openings.get(party_id, ZERO), by_party.get(party_id, []),
            lambda ln, bal: [ln.day, ln.entry_ref, ln.reference, ln.external, ln.description,
                             ln.due, ln.debit or None, ln.credit or None, bal],
            {6: lambda ln: ln.debit, 7: lambda ln: ln.credit}, scope.whole_period,
        ))  # fmt: skip
    subject = ""
    if scope.subject_id:
        code, name = parties.get(_uuid(scope.subject_id), ("", ""))
        subject = f"{code} {name}".strip()
    return columns, [Section(T[lang]["recorded"], blocks)], subject


def _uuid(text: str) -> UUID:
    try:
        return UUID(text)
    except ValueError:
        raise ValidationFailedError(
            "Choose one from the list.", field_errors={"subject_id": ["not found"]}
        ) from None


def _counterparties(ids: set[UUID | None]) -> dict[UUID | None, tuple[str, str]]:
    wanted = [i for i in ids if i]
    if not wanted:
        return {}
    model = apps.get_model("registers", "Counterparty")
    return {c.id: (c.code, c.name) for c in model.objects.filter(id__in=wanted)}


# --- bank accounts -------------------------------------------------------------------------------


def _bank(entity: Any, scope: Scope, lang: Lang) -> tuple[list[Column], list[Section], str]:
    t = T[lang]
    columns = [Column(t["date"], "date", 18), Column(t["entry"], "text", 18),
               Column(t["document"], "text", 24), Column(t["external"], "text", 24),
               Column(t["description"], "text", 88), Column(t["in"], "amount", 24),
               Column(t["out"], "amount", 24), Column(t["balance"], "balance", 28)]  # fmt: skip
    model = apps.get_model("banking", "BankAccount")
    banks = list(model.objects.filter(legal_entity=entity).order_by("name"))
    if scope.subject_id:
        banks = [b for b in banks if str(b.id) == scope.subject_id]
    accounts = {b.ledger_account_id: b for b in banks}
    blocks: list[Block] = []
    statement: list[Block] = []
    if accounts:
        where, params = " AND l.account_id = ANY(%s)", [list(accounts)]
        openings = _openings(entity, scope, "account_id", where, params)
        by_account: dict[UUID, list[_Line]] = defaultdict(list)
        for ln in _lines(entity, scope, where, params):
            by_account[ln.account_id].append(ln)
        for account_id, bank in accounts.items():
            if (
                not by_account.get(account_id)
                and not openings.get(account_id)
                and not scope.subject_id
            ):
                continue
            blocks.append(_running(
                bank.name, openings.get(account_id, ZERO), by_account.get(account_id, []),
                lambda ln, bal: [ln.day, ln.entry_ref, ln.reference, ln.external, ln.description,
                                 ln.debit or None, ln.credit or None, bal],
                {5: lambda ln: ln.debit, 6: lambda ln: ln.credit}, scope.whole_period,
            ))  # fmt: skip
        if scope.whole_period:
            statement = _statement_lines(banks, scope)
    sections = [Section(t["recorded"], blocks)]
    if scope.whole_period:
        sections.append(Section(t["statement"], statement, t["statement_note"]))
    subject = banks[0].name if scope.subject_id and banks else ""
    return columns, sections, subject


def _statement_lines(banks: list[Any], scope: Scope) -> list[Block]:
    model = apps.get_model("banking", "StatementLine")
    found = (model.objects.filter(bank_account__in=banks, status="UNMATCHED",
                                  booking_date__range=(scope.date_from, scope.date_to))
             .order_by("booking_date", "created_at"))  # fmt: skip
    by_bank: dict[UUID, list[Any]] = defaultdict(list)
    for line in found:
        by_bank[line.bank_account_id].append(line)
    blocks = []
    for bank in banks:
        mine = by_bank.get(bank.id, [])
        if not mine:
            continue
        rows: list[list[Cell]] = []
        money_in = money_out = ZERO
        for line in mine:
            amount = Decimal(line.amount)
            text = " · ".join(p for p in (line.description, line.counterparty_name) if p)
            rows.append([line.booking_date, None, line.bank_ref[:50], line.reference[:35], text,
                         amount if amount > 0 else None, -amount if amount < 0 else None,
                         None])  # fmt: skip
            money_in += max(amount, ZERO)
            money_out += max(-amount, ZERO)
        blocks.append(Block(bank.name, rows, {5: money_in, 6: money_out}))
    return blocks


# --- VAT entries ---------------------------------------------------------------------------------


def _vat(entity: Any, scope: Scope, lang: Lang) -> tuple[list[Column], list[Section], str]:
    t = T[lang]
    columns = [Column(t["date"], "date", 18), Column(t["entry"], "text", 18),
               Column(t["tax_point"], "date", 18), Column(t["document"], "text", 24),
               Column(t["description"], "text", 64), Column(t["party"], "text", 40),
               Column(t["type"], "text", 24), Column(t["base"], "amount", 26),
               Column(t["vat_amount"], "amount", 26)]  # fmt: skip
    where = " AND l.vat_code_id IS NOT NULL"
    params: list[Any] = []
    if scope.subject_id:
        where += " AND l.vat_code_id = %s"
        params.append(scope.subject_id)
    # (code, entry) -> the entry's VAT base and VAT for that code
    grouped: dict[str, dict[UUID, list[_Line]]] = defaultdict(lambda: defaultdict(list))
    for ln in _lines(entity, scope, where, params):
        assert ln.vat_code_id is not None  # noqa: S101 - filtered above
        grouped[ln.vat_code_id][ln.entry_id].append(ln)
    codes = {c.id: c for c in VatCode.objects.filter(id__in=list(grouped))}
    parties = _counterparties({ln.counterparty_id for by_entry in grouped.values()
                               for lines in by_entry.values() for ln in lines})  # fmt: skip
    blocks = []
    for code_id in sorted(grouped, key=lambda c: codes[c].code if c in codes else c):
        code = codes.get(code_id)
        name = (
            (code.name_el if lang == "el" and code and code.name_el else code.name) if code else ""
        )
        rows: list[list[Cell]] = []
        total_base = total_vat = ZERO
        for lines in grouped[code_id].values():
            base_lines = [ln for ln in lines if not ln.vat_role]
            vat_lines = [ln for ln in lines if ln.vat_role]
            roles = {ln.vat_role for ln in vat_lines}
            if roles == {"INPUT", "OUTPUT"}:
                kind = t["reverse"]
            elif roles == {"OUTPUT"} or (
                not roles and sum(ln.credit - ln.debit for ln in base_lines) > 0
            ):
                kind = t["sale"]
            else:
                kind = t["purchase"]
            # Shown positive on the usual side: a sale's credits, a purchase's debits.
            sale = kind == t["sale"]
            sign = -1 if sale else 1
            role = "OUTPUT" if sale else "INPUT"
            base = sum((ln.debit - ln.credit for ln in base_lines), ZERO) * sign
            vat = (
                sum((ln.debit - ln.credit for ln in vat_lines if ln.vat_role == role), ZERO) * sign
            )
            first = lines[0]
            party = next(
                (parties.get(ln.counterparty_id) for ln in lines if ln.counterparty_id), None
            )
            rows.append([first.day, first.entry_ref, first.tax_point or first.day,
                         first.reference, first.entry_description,
                         f"{party[0]} {party[1]}" if party else "", kind, base, vat])  # fmt: skip
            total_base += base
            total_vat += vat
        heading = f"{code.code} · {name}" if code else code_id
        blocks.append(Block(heading, rows, {7: total_base, 8: total_vat}))
    subject = codes[scope.subject_id].code if scope.subject_id and scope.subject_id in codes else ""
    return columns, [Section(t["vat"], blocks)], subject


# --- fixed assets --------------------------------------------------------------------------------


def _assets(entity: Any, scope: Scope, lang: Lang) -> tuple[list[Column], list[Section], str]:
    t = T[lang]
    columns = [Column(t["date"], "date", 20), Column(t["type"], "text", 30),
               Column(t["entry"], "text", 20), Column(t["description"], "text", 110),
               Column(t["amount"], "amount", 30),
               Column(t["book_value"], "balance", 34)]  # fmt: skip
    asset_model = apps.get_model("assets", "FixedAsset")
    line_model = apps.get_model("assets", "DepreciationRunLine")
    assets = list(asset_model.objects.filter(legal_entity=entity).order_by("code"))
    if scope.subject_id:
        assets = [a for a in assets if str(a.id) == scope.subject_id]
    run_lines = list(line_model.objects.filter(asset__in=assets, run__cancelled_at__isnull=True)
                     .select_related("run"))  # fmt: skip
    posted = _posted_entries({ln.run.entry_id for ln in run_lines})
    by_asset: dict[UUID, list[tuple[date, str, Decimal]]] = defaultdict(list)
    for ln in run_lines:
        entry = posted.get(ln.run.entry_id)
        if entry is None:
            continue
        if scope.entry_ids is not None and ln.run.entry_id not in scope.entry_ids:
            continue
        by_asset[ln.asset_id].append((entry[0], entry[1], Decimal(ln.amount)))
    blocks = []
    for asset in assets:
        events: list[tuple[date, str, str, str, Decimal]] = []
        if scope.entry_ids is None:
            events.append(
                (asset.acquired_on, t["acquisition"], "", asset.name, Decimal(asset.cost))
            )
        events += [(day, t["depreciation"], ref, asset.name, -amount)
                   for day, ref, amount in by_asset.get(asset.id, [])]  # fmt: skip
        if scope.entry_ids is None and asset.disposed_on:
            events.append((asset.disposed_on, t["disposal"], "", asset.name, ZERO))
        events.sort(key=lambda e: e[0])
        opening = sum((e[4] for e in events if e[0] < scope.date_from), ZERO)
        shown = [e for e in events if scope.date_from <= e[0] <= scope.date_to]
        if not shown and not opening:
            continue
        value = opening
        rows: list[list[Cell]] = []
        for day, kind, ref, text, moved in shown:
            # A disposal takes the book value left out of the books.
            change = -value if kind == t["disposal"] else moved
            value += change
            rows.append([day, kind, ref, text, change, value])
        whole = scope.whole_period
        blocks.append(Block(f"{asset.code} · {asset.name}", rows, {},
                            opening if whole else None, value if whole else None))  # fmt: skip
    subject = f"{assets[0].code} {assets[0].name}" if scope.subject_id and assets else ""
    return columns, [Section(t["fixed-asset"], blocks)], subject


def _posted_entries(entry_ids: set[UUID]) -> dict[UUID, tuple[date, str]]:
    found = (JournalEntry.objects.filter(id__in=entry_ids, status=JournalEntry.Status.POSTED)
             .select_related("journal"))  # fmt: skip
    return {e.id: (e.accounting_date, f"{e.journal.code}-{e.entry_no}") for e in found}
