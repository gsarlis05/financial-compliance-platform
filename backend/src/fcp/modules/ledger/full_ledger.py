"""The general ledger of every account (#269): the detailed ledger, to read, print or export.

For a period (and optionally one account or heading with everything under it, or a range of
account codes), every account with a balance or a movement: its opening balance, every posted
line in date order with a running balance, and its closing balance. Balances are signed
debit-positive and shown as "Dr" or "Cr". Posted entries only, as in every report.

The report checks itself against the trial balance: each account's closing balance must equal its
trial balance at the end of the period, and, for the whole chart, the debits equal the credits.
"""

import csv
import io
import json
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from importlib import resources
from typing import Any, Literal
from uuid import UUID
from xml.sax.saxutils import escape

from django.db import connection

from fcp.core.errors import ValidationFailedError
from fcp.core.export import pdf_fonts, safe_text
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .models import Account
from .reports import trial_balance

ZERO = Decimal(0)
MAX_LINES = 100_000
Lang = Literal["en", "el"]


@dataclass(frozen=True)
class Line:
    entry_id: UUID
    entry_ref: str
    accounting_date: date
    description: str
    reference: str
    memo: str
    debit: Decimal
    credit: Decimal
    balance: Decimal  # running, debit-positive
    external_document_no: str = ""  # the other party's document no. (#287)


@dataclass(frozen=True)
class AccountBlock:
    account_id: UUID
    code: str
    name: str
    name_el: str
    opening: Decimal
    lines: list[Line]
    total_debit: Decimal
    total_credit: Decimal
    closing: Decimal


@dataclass(frozen=True)
class FullLedger:
    entity_name: str
    date_from: date
    date_to: date
    code_from: str
    code_to: str
    accounts: list[AccountBlock]
    total_debit: Decimal
    total_credit: Decimal
    agrees_with_trial_balance: bool
    # The account chosen, with every account under it when it is a heading: (code, name, name_el).
    account: tuple[str, str, str] | None = None

    @property
    def whole_chart(self) -> bool:
        return not self.code_from and not self.code_to and self.account is None

    @property
    def line_count(self) -> int:
        return sum(len(a.lines) for a in self.accounts)


def build(  # noqa: PLR0913 - the period and three optional filters
    ctx: WorkspaceContext,
    entity_id: UUID,
    *,
    date_from: date,
    date_to: date,
    code_from: str = "",
    code_to: str = "",
    account_id: UUID | None = None,
    entry_ids: frozenset[UUID] | None = None,
) -> FullLedger:
    """``entry_ids``: only these entries' lines (one posting of Posted journals, #292), without
    opening balances or the check against the trial balance."""
    entity = get_entity(ctx, entity_id, "reports.read")
    if date_to < date_from:
        raise ValidationFailedError(
            "The end of the period is before its start.",
            field_errors={"date_to": ["before date_from"]},
        )
    accounts = Account.objects.filter(legal_entity=entity)
    if code_from:
        accounts = accounts.filter(code__gte=code_from)
    if code_to:
        accounts = accounts.filter(code__lte=code_to)
    chosen = None
    if account_id is not None:
        everything = list(Account.objects.filter(legal_entity=entity))
        chosen = next((a for a in everything if a.id == account_id), None)
        if chosen is None:
            raise ValidationFailedError(
                "Choose an account of this entity.", field_errors={"account_id": ["not found"]}
            )
        under = _with_descendants(chosen.id, everything)
        accounts = accounts.filter(id__in=under)
    chart = {a.id: a for a in accounts}
    only = "AND e.id = ANY(%s) " if entry_ids is not None else ""
    args: list[Any] = [entity.id, date_from, date_to, *([list(entry_ids)] if entry_ids else [])]
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT l.account_id, coalesce(sum(l.debit - l.credit), 0) "
            "FROM ledger_journal_line l JOIN ledger_journal_entry e ON e.id = l.entry_id "
            "WHERE e.legal_entity_id = %s AND e.status = 'POSTED' AND e.accounting_date < %s "
            "GROUP BY l.account_id",
            [entity.id, date_from],
        )
        openings = {row[0]: row[1] for row in cursor.fetchall()} if entry_ids is None else {}
        cursor.execute(
            "SELECT count(*) FROM ledger_journal_line l "
            "JOIN ledger_journal_entry e ON e.id = l.entry_id WHERE e.legal_entity_id = %s "
            "AND e.status = 'POSTED' AND e.accounting_date BETWEEN %s AND %s",
            [entity.id, date_from, date_to],
        )
        counted = cursor.fetchone()
        if counted and counted[0] > MAX_LINES:
            raise ValidationFailedError(
                f"The period has {counted[0]:,} ledger lines; choose a shorter period or a range "
                f"of accounts (at most {MAX_LINES:,} lines)."
            )
        cursor.execute(
            "SELECT l.account_id, e.id, j.code, e.entry_no, e.accounting_date, e.description, "
            "l.reference, l.memo, l.debit, l.credit, l.external_document_no "
            "FROM ledger_journal_line l JOIN ledger_journal_entry e ON e.id = l.entry_id "
            "JOIN ledger_journal j ON j.id = e.journal_id "
            "WHERE e.legal_entity_id = %s AND e.status = 'POSTED' "
            "AND e.accounting_date BETWEEN %s AND %s "
            + only
            + "ORDER BY e.accounting_date, e.posting_seq, l.line_no",
            args,
        )
        rows = cursor.fetchall()
    moved: dict[UUID, list[Any]] = {}
    for row in rows:
        if row[0] in chart:
            moved.setdefault(row[0], []).append(row)
    blocks: list[AccountBlock] = []
    for account in sorted(chart.values(), key=lambda a: a.code):
        opening = openings.get(account.id, ZERO)
        mine = moved.get(account.id, [])
        if not mine and not opening:
            continue
        running, lines = opening, []
        for _, entry_id, journal, entry_no, day, description, reference, memo, dr, cr, ext in mine:
            running += dr - cr
            lines.append(
                Line(
                    entry_id,
                    f"{journal}-{entry_no}",
                    day,
                    description,
                    reference,
                    memo,
                    dr,
                    cr,
                    running,
                    ext,
                )
            )
        blocks.append(
            AccountBlock(
                account.id,
                account.code,
                account.name,
                account.name_el,
                opening,
                lines,
                sum((ln.debit for ln in lines), ZERO),
                sum((ln.credit for ln in lines), ZERO),
                running,
            )
        )
    tb = trial_balance(ctx, entity_id, as_of=date_to)
    closing = {r.account_id: r.debit_total - r.credit_total for r in tb.rows}
    shown = {b.account_id for b in blocks}
    agrees = all(b.closing == closing.get(b.account_id, ZERO) for b in blocks) and all(
        key in shown for key, value in closing.items() if value and key in chart
    )
    total_debit = sum((b.total_debit for b in blocks), ZERO)
    total_credit = sum((b.total_credit for b in blocks), ZERO)
    if not code_from and not code_to and chosen is None:
        agrees = agrees and total_debit == total_credit
    # One posting: its own debits and credits must agree.
    agrees = total_debit == total_credit if entry_ids is not None else agrees
    return FullLedger(
        entity.legal_name,
        date_from,
        date_to,
        code_from,
        code_to,
        blocks,
        total_debit,
        total_credit,
        agrees,
        (chosen.code, chosen.name, chosen.name_el) if chosen else None,
    )


def _with_descendants(root: UUID, accounts: list[Any]) -> set[UUID]:
    """The account and every account under it (a heading's whole branch of the chart)."""
    children: dict[UUID, list[UUID]] = {}
    for a in accounts:
        if a.parent_id is not None:
            children.setdefault(a.parent_id, []).append(a.id)
    found, todo = {root}, [root]
    while todo:
        for child in children.get(todo.pop(), []):
            if child not in found:
                found.add(child)
                todo.append(child)
    return found


# --- exports ------------------------------------------------------------------------------------

# The labels in English and Greek (Greek text lives in data, as everywhere in the code base).
_TEXT: dict[str, dict[str, str]] = json.loads(
    resources.files(__package__).joinpath("full_ledger_text.json").read_text(encoding="utf-8")
)


def _amount(value: Decimal, lang: Lang) -> str:
    text = f"{value:,.2f}"
    if lang == "el":
        text = text.replace(",", "\u2009").replace(".", ",").replace("\u2009", ".")
    return text


def _side(value: Decimal, lang: Lang) -> str:
    """A balance as an amount with Dr or Cr ("0.00" when nil)."""
    t = _TEXT[lang]
    if not value:
        return _amount(ZERO, lang)
    return f"{_amount(abs(value), lang)} {t['dr'] if value > 0 else t['cr']}"


def _name(block: AccountBlock, lang: Lang) -> str:
    return block.name_el if lang == "el" and block.name_el else block.name


def _dmy(day: date) -> str:
    return day.strftime("%d/%m/%Y")


def _period(gl: FullLedger) -> str:
    return f"{_dmy(gl.date_from)} \u2013 {_dmy(gl.date_to)}"


def _scope(gl: FullLedger, lang: Lang) -> str:
    t = _TEXT[lang]
    if gl.whole_chart:
        return ""
    parts = []
    if gl.account is not None:
        code, name, name_el = gl.account
        parts.append(f"{code} {name_el if lang == 'el' and name_el else name}")
    if gl.code_from or gl.code_to:
        parts.append(f"{t['accounts']} {gl.code_from or '…'}\u2013{gl.code_to or '…'}")
    return "".join(f" · {p}" for p in parts)


def to_csv(gl: FullLedger, lang: Lang = "en") -> str:
    t = _TEXT[lang]
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(
        [
            "Account",
            "Name",
            t["date"],
            t["entry"],
            t["description"],
            t["reference"],
            t["external"],
            t["debit"],
            t["credit"],
            t["balance"],
        ]
    )
    for b in gl.accounts:
        code, name = safe_text(b.code), safe_text(_name(b, lang))
        writer.writerow(
            [
                code,
                name,
                gl.date_from.isoformat(),
                "",
                t["opening"],
                "",
                "",
                "",
                "",
                f"{b.opening:.2f}",
            ]
        )
        for ln in b.lines:
            writer.writerow(
                [
                    code,
                    name,
                    ln.accounting_date.isoformat(),
                    ln.entry_ref,
                    safe_text(ln.description),
                    safe_text(ln.reference),
                    safe_text(ln.external_document_no),
                    f"{ln.debit:.2f}",
                    f"{ln.credit:.2f}",
                    f"{ln.balance:.2f}",
                ]
            )
        writer.writerow(
            [
                code,
                name,
                gl.date_to.isoformat(),
                "",
                t["closing"],
                "",
                "",
                f"{b.total_debit:.2f}",
                f"{b.total_credit:.2f}",
                f"{b.closing:.2f}",
            ]
        )
    writer.writerow(
        [
            "",
            t["grand"],
            "",
            "",
            "",
            "",
            "",
            f"{gl.total_debit:.2f}",
            f"{gl.total_credit:.2f}",
            "",
        ]
    )
    return out.getvalue()


def to_xlsx(gl: FullLedger, lang: Lang = "en", *, generated: datetime) -> bytes:
    from openpyxl import Workbook  # noqa: PLC0415 (only exports need openpyxl)
    from openpyxl.styles import Font  # noqa: PLC0415

    t = _TEXT[lang]
    book = Workbook()
    sheet = book.active
    assert sheet is not None  # noqa: S101 - a new workbook has one sheet
    sheet.title = "GL"
    sheet.append([safe_text(gl.entity_name)])
    sheet.append([f"{t['title']} · {_period(gl)}{_scope(gl, lang)}"])
    sheet.append(
        [
            f"{t['posted']} {t['agrees'] if gl.agrees_with_trial_balance else t['differs']}"
            f" {t['generated']} {generated:%d/%m/%Y %H:%M}"
        ]
    )
    sheet["A1"].font = Font(bold=True, size=13)
    sheet["A2"].font = Font(bold=True)
    sheet.append([])
    sheet.append(
        [
            t["date"],
            t["entry"],
            t["description"],
            t["reference"],
            t["external"],
            t["debit"],
            t["credit"],
            t["balance"],
        ]
    )
    for cell in sheet[5]:
        cell.font = Font(bold=True)
    money = "#,##0.00;-#,##0.00;0.00"
    for b in gl.accounts:
        sheet.append([f"{safe_text(b.code)} · {safe_text(_name(b, lang))}"])
        sheet.cell(sheet.max_row, 1).font = Font(bold=True)
        sheet.append([gl.date_from, "", t["opening"], "", "", None, None, b.opening])
        for ln in b.lines:
            sheet.append(
                [
                    ln.accounting_date,
                    ln.entry_ref,
                    safe_text(ln.description),
                    safe_text(ln.reference),
                    safe_text(ln.external_document_no),
                    ln.debit,
                    ln.credit,
                    ln.balance,
                ]
            )
        sheet.append(
            [gl.date_to, "", t["closing"], "", "", b.total_debit, b.total_credit, b.closing]
        )
        for cell in sheet[sheet.max_row]:
            cell.font = Font(bold=True)
        sheet.append([])
    sheet.append(["", "", t["grand"], "", "", gl.total_debit, gl.total_credit, None])
    for cell in sheet[sheet.max_row]:
        cell.font = Font(bold=True)
    for row in sheet.iter_rows(min_row=6):
        row[0].number_format = "DD/MM/YYYY"
        for cell in row[5:8]:
            cell.number_format = money
    for column, width in zip("ABCDEFGH", (12, 11, 46, 16, 18, 15, 15, 16), strict=True):
        sheet.column_dimensions[column].width = width
    sheet.freeze_panes = "A6"
    buffer = io.BytesIO()
    book.save(buffer)
    return buffer.getvalue()


# Page layout in points. ReportLab takes floats; these are sizes, never amounts.
BODY, BODY_LEADING = 7.5, 9  # fcp-lint: allow-float (PDF layout, not an amount)
RULE = 0.5  # fcp-lint: allow-float (PDF layout, not an amount)


def to_pdf(gl: FullLedger, lang: Lang = "en", *, generated: datetime) -> bytes:
    from reportlab.lib import colors  # noqa: PLC0415 (only exports need ReportLab)
    from reportlab.lib.pagesizes import A4, landscape  # noqa: PLC0415
    from reportlab.lib.styles import ParagraphStyle  # noqa: PLC0415
    from reportlab.lib.units import mm  # noqa: PLC0415
    from reportlab.platypus import (  # noqa: PLC0415
        Flowable,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    regular, bold = pdf_fonts()
    t = _TEXT[lang]
    cell = ParagraphStyle("cell", fontName=regular, fontSize=BODY, leading=BODY_LEADING)
    head = ParagraphStyle("head", fontName=bold, fontSize=9, leading=11)
    note = ParagraphStyle(
        "note",
        fontName=regular,
        fontSize=BODY,
        leading=BODY_LEADING,
        textColor=colors.HexColor("#555555"),
    )
    title = f"{gl.entity_name} · {t['title']} · {_period(gl)}{_scope(gl, lang)}"
    stamp = f"{t['generated']} {generated:%d/%m/%Y %H:%M}"

    def frame(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont(bold, 10)
        canvas.drawString(12 * mm, doc.pagesize[1] - 10 * mm, title)
        canvas.setFont(regular, 7)
        canvas.drawString(12 * mm, 7 * mm, f"{t['posted']} {stamp}")
        canvas.drawRightString(doc.pagesize[0] - 12 * mm, 7 * mm, f"{t['page']} {doc.page}")
        canvas.restoreState()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(
        buffer,
        pagesize=landscape(A4),
        leftMargin=12 * mm,
        rightMargin=12 * mm,
        topMargin=15 * mm,
        bottomMargin=13 * mm,
        title=title,
    )
    widths = [20 * mm, 18 * mm, 87 * mm, 29 * mm, 29 * mm, 27 * mm, 27 * mm, 34 * mm]
    header = [
        t["date"],
        t["entry"],
        t["description"],
        t["reference"],
        t["external"],
        t["debit"],
        t["credit"],
        t["balance"],
    ]
    base_style: list[tuple[Any, ...]] = [
        ("FONT", (0, 0), (-1, -1), regular, BODY),
        ("FONT", (0, 0), (-1, 0), bold, BODY),
        ("ALIGN", (5, 0), (-1, -1), "RIGHT"),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LINEBELOW", (0, 0), (-1, 0), RULE, colors.black),
        ("TOPPADDING", (0, 0), (-1, -1), 1),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
    ]
    story: list[Flowable] = [
        Paragraph(escape(t["agrees"] if gl.agrees_with_trial_balance else t["differs"]), note),
        Spacer(1, 2 * mm),
    ]
    for b in gl.accounts:
        story.append(Paragraph(escape(f"{b.code} · {_name(b, lang)}"), head))
        data: list[list[object]] = [
            list(header),
            [_dmy(gl.date_from), "", t["opening"], "", "", "", "", _side(b.opening, lang)],
        ]
        for ln in b.lines:
            data.append(
                [
                    _dmy(ln.accounting_date),
                    ln.entry_ref,
                    Paragraph(escape(ln.description), cell),
                    escape(ln.reference[:20]),
                    escape(ln.external_document_no[:20]),
                    _amount(ln.debit, lang) if ln.debit else "",
                    _amount(ln.credit, lang) if ln.credit else "",
                    _side(ln.balance, lang),
                ]
            )
        data.append(
            [
                _dmy(gl.date_to),
                "",
                t["closing"],
                "",
                "",
                _amount(b.total_debit, lang),
                _amount(b.total_credit, lang),
                _side(b.closing, lang),
            ]
        )
        last = len(data) - 1
        table = Table(data, colWidths=widths, repeatRows=1)
        table.setStyle(
            TableStyle(
                [
                    *base_style,
                    ("FONT", (0, last), (-1, last), bold, BODY),
                    ("LINEABOVE", (5, last), (-1, last), RULE, colors.black),
                ]
            )
        )
        story += [table, Spacer(1, 4 * mm)]
    totals = Table(
        [
            [
                "",
                "",
                t["grand"],
                "",
                "",
                _amount(gl.total_debit, lang),
                _amount(gl.total_credit, lang),
                "",
            ]
        ],
        colWidths=widths,
    )
    totals.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), bold, BODY),
                ("ALIGN", (5, 0), (-1, -1), "RIGHT"),
                ("LINEABOVE", (5, 0), (6, 0), RULE, colors.black),
                ("LINEBELOW", (5, 0), (6, 0), RULE, colors.black),
            ]
        )
    )
    story.append(totals)
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return buffer.getvalue()
