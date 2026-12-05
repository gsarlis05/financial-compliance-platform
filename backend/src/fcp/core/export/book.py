"""A printed ledger (#292): one renderer for every sub-ledger (customer, vendor, bank account, VAT
entries, fixed asset), to CSV, XLSX and PDF.

A book has a title, an entity and a period, its columns, and one or more sections (for example a
bank account's recorded movements, then its statement lines not yet in the books). A section has
blocks, one per subject (a customer, a bank account, a VAT code...), each with an optional opening
balance, its rows, its totals and an optional closing balance. Amounts are ``Decimal``; floats are
used only for page layout.
"""

import csv
import io
import json
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from importlib import resources
from typing import Any, Literal
from xml.sax.saxutils import escape

from . import pdf_fonts, safe_text

Lang = Literal["en", "el"]
Kind = Literal["text", "date", "amount", "balance"]
Cell = str | date | Decimal | None


@dataclass(frozen=True)
class Column:
    header: str
    kind: Kind = "text"
    width: int = 20  # millimetres on an A4 landscape page; characters / 2 in a spreadsheet


@dataclass(frozen=True)
class Block:
    heading: str
    rows: list[list[Cell]]
    totals: dict[int, Decimal] = field(default_factory=dict)  # column index -> total
    opening: Decimal | None = None
    closing: Decimal | None = None


@dataclass(frozen=True)
class Section:
    title: str
    blocks: list[Block]
    note: str = ""


@dataclass(frozen=True)
class Book:
    entity_name: str
    title: str
    date_from: date
    date_to: date
    columns: list[Column]
    sections: list[Section]
    scope: str = ""  # e.g. "customer C001", "posted journal 12"

    @property
    def balance_column(self) -> int | None:
        return next((i for i, c in enumerate(self.columns) if c.kind == "balance"), None)


TEXT: dict[str, dict[str, str]] = json.loads(
    resources.files(__package__).joinpath("book_text.json").read_text(encoding="utf-8")
)


def _dmy(day: date) -> str:
    return f"{day:%d/%m/%Y}"


def amount_text(value: Decimal, lang: Lang) -> str:
    text = f"{value:,.2f}"
    return text.replace(",", "\0").replace(".", ",").replace("\0", ".") if lang == "el" else text


def _period(book: Book) -> str:
    return f"{_dmy(book.date_from)}{TEXT['en']['to']}{_dmy(book.date_to)}"


def _heading(book: Book) -> str:
    scope = f" · {book.scope}" if book.scope else ""
    return f"{book.title} · {_period(book)}{scope}"


def _marker_row(book: Book, label: str, day: date, value: Decimal) -> list[Cell]:
    """An opening or closing balance row: the label in the first text column after the date."""
    row: list[Cell] = [None] * len(book.columns)
    first_text = next((i for i, c in enumerate(book.columns) if c.kind == "text"), 0)
    dated = next((i for i, c in enumerate(book.columns) if c.kind == "date"), None)
    if dated is not None:
        row[dated] = day
    row[first_text] = label
    if book.balance_column is not None:
        row[book.balance_column] = value
    return row


def _totals_row(book: Book, block: Block, label: str) -> list[Cell]:
    row: list[Cell] = [None] * len(book.columns)
    row[next((i for i, c in enumerate(book.columns) if c.kind == "text"), 0)] = label
    for index, value in block.totals.items():
        row[index] = value
    return row


def rows_of(book: Book, block: Block, lang: Lang) -> list[tuple[str, list[Cell]]]:
    """Every row of a block in reading order, tagged "opening", "line", "totals" or "closing"."""
    t = TEXT[lang]
    out: list[tuple[str, list[Cell]]] = []
    if block.opening is not None:
        out.append(("opening", _marker_row(book, t["opening"], book.date_from, block.opening)))
    out += [("line", row) for row in block.rows]
    if block.totals:
        out.append(("totals", _totals_row(book, block, t["totals"])))
    if block.closing is not None:
        out.append(("closing", _marker_row(book, t["closing"], book.date_to, block.closing)))
    return out


def _plain(cell: Cell, kind: Kind) -> str:
    if cell is None:
        return ""
    if isinstance(cell, Decimal):
        return f"{cell:.2f}"
    if isinstance(cell, date):
        return cell.isoformat()
    return safe_text(cell) if kind == "text" else cell


def to_csv(book: Book, lang: Lang = "en") -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow([safe_text(book.entity_name)])
    writer.writerow([_heading(book)])
    for section in book.sections:
        writer.writerow([])
        writer.writerow([safe_text(section.title)])
        writer.writerow([c.header for c in book.columns])
        for block in section.blocks:
            writer.writerow([safe_text(block.heading)])
            for _, row in rows_of(book, block, lang):
                writer.writerow(
                    [_plain(cell, c.kind) for cell, c in zip(row, book.columns, strict=True)]
                )
    return out.getvalue()


def to_xlsx(book: Book, lang: Lang = "en", *, generated: datetime) -> bytes:
    from openpyxl import Workbook  # noqa: PLC0415 (only exports need openpyxl)
    from openpyxl.styles import Font  # noqa: PLC0415
    from openpyxl.utils import get_column_letter  # noqa: PLC0415

    t = TEXT[lang]
    workbook = Workbook()
    sheet = workbook.active
    assert sheet is not None  # noqa: S101 - a new workbook has one sheet
    sheet.title = "Ledger"
    sheet.append([safe_text(book.entity_name)])
    sheet.append([_heading(book)])
    sheet.append([f"{t['generated']} {generated:%d/%m/%Y %H:%M}"])
    sheet["A1"].font = Font(bold=True, size=13)
    sheet["A2"].font = Font(bold=True)
    money = "#,##0.00;-#,##0.00;0.00"
    for section in book.sections:
        sheet.append([])
        sheet.append([safe_text(section.title)])
        sheet.cell(sheet.max_row, 1).font = Font(bold=True, size=12)
        sheet.append([c.header for c in book.columns])
        for cell in sheet[sheet.max_row]:
            cell.font = Font(bold=True)
        for block in section.blocks:
            sheet.append([safe_text(block.heading)])
            sheet.cell(sheet.max_row, 1).font = Font(bold=True)
            for tag, row in rows_of(book, block, lang):
                sheet.append([safe_text(v) if isinstance(v, str) else v for v in row])
                for index, column in enumerate(book.columns, start=1):
                    cell = sheet.cell(sheet.max_row, index)
                    if column.kind in ("amount", "balance"):
                        cell.number_format = money
                    elif column.kind == "date":
                        cell.number_format = "DD/MM/YYYY"
                    if tag != "line":
                        cell.font = Font(bold=True)
    for index, column in enumerate(book.columns, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = max(10, column.width // 2 + 4)
    buffer = io.BytesIO()
    workbook.save(buffer)
    return buffer.getvalue()


# Page layout in points. ReportLab takes floats; these are sizes, never amounts.
BODY, BODY_LEADING = 7.5, 9  # fcp-lint: allow-float (PDF layout, not an amount)
RULE = 0.5  # fcp-lint: allow-float (PDF layout, not an amount)
HEADER, HEADER_LEADING = 7, 8.5  # fcp-lint: allow-float (PDF layout, not an amount)


def _pdf_cell(cell: Cell, column: Column, lang: Lang, style: Any) -> object:
    from reportlab.platypus import Paragraph  # noqa: PLC0415

    if cell is None:
        return ""
    if isinstance(cell, Decimal):
        if column.kind == "balance":
            side = TEXT[lang]["dr" if cell >= 0 else "cr"]
            return f"{amount_text(abs(cell), lang)} {side}"
        return amount_text(cell, lang)
    if isinstance(cell, date):
        return _dmy(cell)
    return Paragraph(escape(cell), style) if column.kind == "text" else escape(cell)


def to_pdf(book: Book, lang: Lang = "en", *, generated: datetime) -> bytes:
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
    t = TEXT[lang]
    cell_style = ParagraphStyle("cell", fontName=regular, fontSize=BODY, leading=BODY_LEADING)
    # Column headers wrap rather than overlap when a wide book is scaled to the page.
    header_left = ParagraphStyle("header", fontName=bold, fontSize=HEADER, leading=HEADER_LEADING)
    header_right = ParagraphStyle("header_right", parent=header_left, alignment=2)
    head = ParagraphStyle("head", fontName=bold, fontSize=9, leading=11)
    section_head = ParagraphStyle("section", fontName=bold, fontSize=11, leading=14)
    note = ParagraphStyle("note", fontName=regular, fontSize=BODY, leading=BODY_LEADING,
                          textColor=colors.HexColor("#555555"))  # fmt: skip
    title = f"{book.entity_name} · {_heading(book)}"
    stamp = f"{t['generated']} {generated:%d/%m/%Y %H:%M}"

    def frame(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont(bold, 10)
        canvas.drawString(12 * mm, doc.pagesize[1] - 10 * mm, title)
        canvas.setFont(regular, 7)
        canvas.drawString(12 * mm, 7 * mm, stamp)
        canvas.drawRightString(doc.pagesize[0] - 12 * mm, 7 * mm, f"{t['page']} {doc.page}")
        canvas.restoreState()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=landscape(A4), leftMargin=12 * mm,
                            rightMargin=12 * mm, topMargin=15 * mm, bottomMargin=13 * mm,
                            title=title)  # fmt: skip
    total_width = sum(c.width for c in book.columns)
    scale = min(1, 273 / total_width)  # fcp-lint: allow-float (PDF layout, not an amount)
    widths = [c.width * scale * mm for c in book.columns]
    right = [i for i, c in enumerate(book.columns) if c.kind in ("amount", "balance")]
    story: list[Flowable] = []
    for section in book.sections:
        story.append(Paragraph(escape(section.title), section_head))
        if section.note:
            story.append(Paragraph(escape(section.note), note))
        story.append(Spacer(1, 2 * mm))
        if not section.blocks:
            story += [Paragraph(escape(t["none"]), note), Spacer(1, 4 * mm)]
        for block in section.blocks:
            story.append(Paragraph(escape(block.heading), head))
            data: list[list[object]] = [[
                Paragraph(escape(c.header), header_right if i in right else header_left)
                for i, c in enumerate(book.columns)
            ]]  # fmt: skip
            bold_rows: list[int] = []
            for tag, row in rows_of(book, block, lang):
                data.append([_pdf_cell(v, c, lang, cell_style)
                             for v, c in zip(row, book.columns, strict=True)])  # fmt: skip
                if tag != "line":
                    bold_rows.append(len(data) - 1)
            style: list[tuple[Any, ...]] = [
                ("FONT", (0, 0), (-1, -1), regular, BODY),
                ("FONT", (0, 0), (-1, 0), bold, BODY),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, 0), (-1, 0), RULE, colors.black),
                ("TOPPADDING", (0, 0), (-1, -1), 1),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1),
                ("LEFTPADDING", (0, 0), (-1, 0), 3),
                ("RIGHTPADDING", (0, 0), (-1, 0), 3),
                *[("ALIGN", (i, 0), (i, -1), "RIGHT") for i in right],
                *[("FONT", (0, r), (-1, r), bold, BODY) for r in bold_rows],
            ]
            table = Table(data, colWidths=widths, repeatRows=1)
            table.setStyle(TableStyle(style))
            story += [table, Spacer(1, 4 * mm)]
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return buffer.getvalue()


__all__ = ["Block", "Book", "Column", "Section", "to_csv", "to_pdf", "to_xlsx"]
