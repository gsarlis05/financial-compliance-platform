"""Payslips (#299): one A4 page per employee of a pay run, in English or Greek, as a PDF.

A payslip shows what the pay run recorded for the employee (it never recalculates): earnings,
the employee's contributions with base and rate, PAYE and net pay; the employer's contributions
for information; and the year to date from the live pay runs of the same tax year up to this
month. It names the rule set used and, until a professional verifies the rates, says so.
"""

import io
import json
from calendar import monthrange
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from importlib import resources
from typing import Any
from uuid import UUID
from xml.sax.saxutils import escape

from fcp.core.errors import NotFoundError
from fcp.core.export import pdf_fonts
from fcp.core.export.book import Lang, amount_text
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .models import PayRun, PayRunLine
from .runs import RunView, run, run_views
from .services import READ

TEXT: dict[str, dict[str, Any]] = json.loads(
    resources.files(__package__).joinpath("report_text.json").read_text("utf-8")
)["payslip"]
ZERO = Decimal("0.00")
SMALL, RULE, PAD = 7.5, 0.5, 1.5  # fcp-lint: allow-float (PDF layout, not an amount)


@dataclass(frozen=True)
class YearToDate:
    gross: Decimal = ZERO
    contributions: Decimal = ZERO
    paye: Decimal = ZERO
    net: Decimal = ZERO


def year_to_date(views: list[RunView], run: RunView) -> dict[Any, YearToDate]:
    """Per employee: the live runs of the run's year up to and including its month."""
    totals: dict[Any, YearToDate] = {}
    for v in views:
        if not v.live or v.run.month.year != run.run.month.year or v.run.month > run.run.month:
            continue
        for ln in v.lines:
            t = totals.get(ln.employee_id, YearToDate())
            totals[ln.employee_id] = YearToDate(t.gross + ln.gross,
                                                t.contributions + ln.employee_contributions,
                                                t.paye + ln.paye, t.net + ln.net)  # fmt: skip
    return totals


def _earning(t: dict[str, Any], key: str, line: PayRunLine, month: date) -> str:
    """The earning's label; a part month's salary says the days employed."""
    if key != "salary" or not line.days:
        return str(t[key])
    of = monthrange(month.year, month.month)[1]
    return f"{t[key]} ({t['days'].format(days=line.days, of=of)})"


def rate_text(value: str) -> str:
    return f"{(Decimal(value) * 100).normalize():f}%"


def pdf_table(rows: list[list[str]], widths: list[int], bold_rows: tuple[int, ...],
              regular: str, bold: str) -> Any:  # fmt: skip
    """A label/amount table: a bold, ruled header row, amounts on the right, bold total rows."""
    from reportlab.lib import colors  # noqa: PLC0415 (only exports need ReportLab)
    from reportlab.lib.units import mm  # noqa: PLC0415
    from reportlab.platypus import Table, TableStyle  # noqa: PLC0415

    tbl = Table(rows, colWidths=[w * mm for w in widths])
    tbl.setStyle(TableStyle([
        ("FONT", (0, 0), (-1, -1), regular, 9),
        ("FONT", (0, 0), (-1, 0), bold, 9),
        ("LINEBELOW", (0, 0), (-1, 0), RULE, colors.black),
        ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), PAD),
        ("BOTTOMPADDING", (0, 0), (-1, -1), PAD),
        *[("FONT", (0, r), (-1, r), bold, 9) for r in bold_rows],
        *[("LINEABOVE", (0, r), (-1, r), RULE, colors.black) for r in bold_rows],
    ]))  # fmt: skip
    return tbl


def _earnings(
    t: dict[str, Any], ln: PayRunLine, month: date, money: Callable[[Decimal], str]
) -> tuple[list[list[str]], int]:
    """The earnings rows and the index of the gross row; benefits in kind come below gross:
    taxable, but not paid in cash (#305)."""
    rows = [[t["earnings"], t["amount"]]]
    for key in ("salary", "overtime", "bonus", "thirteenth"):
        value = getattr(ln, key)
        if value or key == "salary":
            rows.append([_earning(t, key, ln, month), money(value)])
    rows.append([t["gross"], money(ln.gross)])
    total = len(rows) - 1
    if ln.benefits:
        rows.append([t["benefits"], money(ln.benefits)])
    return rows, total


def to_pdf(
    entity_name: str, run: RunView, lines: list[PayRunLine], ytd: dict[Any, YearToDate],
    lang: Lang = "en", *, generated: datetime,
) -> bytes:  # fmt: skip
    from reportlab.lib import colors  # noqa: PLC0415 (only exports need ReportLab)
    from reportlab.lib.pagesizes import A4  # noqa: PLC0415
    from reportlab.lib.styles import ParagraphStyle  # noqa: PLC0415
    from reportlab.lib.units import mm  # noqa: PLC0415
    from reportlab.platypus import (  # noqa: PLC0415
        Flowable,
        PageBreak,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
    )

    regular, bold = pdf_fonts()
    t = TEXT[lang]
    body = ParagraphStyle("body", fontName=regular, fontSize=9, leading=12)
    small = ParagraphStyle("small", fontName=regular, fontSize=SMALL, leading=10,
                           textColor=colors.HexColor("#555555"))  # fmt: skip
    title_style = ParagraphStyle("title", fontName=bold, fontSize=15, leading=19)

    def money(value: Decimal) -> str:
        return amount_text(value, lang)

    month = f"{run.run.month:%m/%Y}"
    rules = run.run.rules
    rules_text = t["rules"].format(rules=rules.get("id", ""))
    if not rules.get("verified"):
        rules_text += " " + t["pending"]

    def table(rows: list[list[str]], widths: list[int], bold_rows: tuple[int, ...] = ()) -> Any:
        return pdf_table(rows, widths, bold_rows, regular, bold)

    story: list[Flowable] = []
    for i, ln in enumerate(lines):
        if i:
            story.append(PageBreak())
        e = ln.employee
        story += [
            Paragraph(escape(f"{t['title']} {month}"), title_style),
            Paragraph(escape(entity_name), body),
            Spacer(1, 3 * mm),
            table([[t["employee"], ""], [t["code"], e.code], [t["name"], e.name],
                   [t["si_no"], e.social_insurance_no or "-"], [t["tic"], e.tax_id or "-"],
                   [t["month"], month], [t["pay_date"], f"{run.run.pay_date:%d/%m/%Y}"]],
                  [60, 110]),
        ]  # fmt: skip
        earnings, total = _earnings(t, ln, run.run.month, money)
        story += [Spacer(1, 4 * mm), table(earnings, [110, 60], (total,))]
        mine = [c for c in ln.contributions if c["payer"] == "EMPLOYEE"]
        deductions = [[t["deductions"], t["base"], t["rate"], t["amount"]]]
        deductions += [[t["c"].get(c["code"], c["code"]), money(Decimal(c["base"])),
                        rate_text(c["rate"]), money(Decimal(c["amount"]))]
                       for c in mine]  # fmt: skip
        deductions.append([t["paye"], "", "", money(ln.paye)])
        deductions.append([t["total_deductions"], "", "",
                           money(ln.employee_contributions + ln.paye)])  # fmt: skip
        story += [Spacer(1, 4 * mm),
                  table(deductions, [80, 35, 20, 35], (len(deductions) - 1,)),
                  Spacer(1, 2 * mm),
                  table([[t["net"], money(ln.net)]], [110, 60], (0,))]  # fmt: skip
        employer = [[t["employer"], t["base"], t["rate"], t["amount"]]]
        employer += [[t["c"].get(c["code"], c["code"]), money(Decimal(c["base"])),
                      rate_text(c["rate"]), money(Decimal(c["amount"]))]
                     for c in ln.contributions if c["payer"] == "EMPLOYER"]  # fmt: skip
        employer.append([t["total_employer"], "", "", money(ln.employer_contributions)])
        employer.append([t["cost"], "", "", money(ln.gross + ln.employer_contributions)])
        story += [Spacer(1, 4 * mm),
                  table(employer, [80, 35, 20, 35],
                        (len(employer) - 2, len(employer) - 1))]  # fmt: skip
        y = ytd.get(ln.employee_id, YearToDate())
        story += [Spacer(1, 4 * mm),
                  table([[f"{t['ytd']} {run.run.month.year}", t["amount"]],
                         [t["ytd_gross"], money(y.gross)],
                         [t["ytd_contributions"], money(y.contributions)],
                         [t["ytd_paye"], money(y.paye)], [t["ytd_net"], money(y.net)]],
                        [110, 60]),
                  Spacer(1, 5 * mm),
                  Paragraph(escape(rules_text), small),
                  Paragraph(escape(t["footer"]), small)]  # fmt: skip

    stamp = f"{generated:%d/%m/%Y %H:%M}"

    def frame(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont(regular, 7)
        canvas.drawString(18 * mm, 9 * mm, f"{entity_name} · {t['title']} {month} · {stamp}")
        canvas.restoreState()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=18 * mm, bottomMargin=16 * mm,
                            title=f"{t['title']} {month}")  # fmt: skip
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return buffer.getvalue()


def payslips_pdf(
    ctx: WorkspaceContext, entity_id: UUID, run_id: UUID, *, employee_id: UUID | None = None,
    lang: Lang = "en", generated: datetime,
) -> tuple[bytes, str]:  # fmt: skip
    """The payslips of a pay run (or of one employee in it) as one PDF, and its file name."""
    entity = get_entity(ctx, entity_id, READ)
    view = run(ctx, entity.id, run_id)
    lines = [ln for ln in view.lines if employee_id is None or ln.employee_id == employee_id]
    if not lines:
        raise NotFoundError("The employee is not in this pay run.")
    year = list(
        PayRun.objects.filter(legal_entity_id=entity.id, month__year=view.run.month.year,
                              month__lte=view.run.month, cancelled_at__isnull=True)
        .prefetch_related("lines__employee")
    )  # fmt: skip
    pdf = to_pdf(entity.legal_name, view, lines, year_to_date(run_views(year), view), lang,
                 generated=generated)  # fmt: skip
    who = f"-{lines[0].employee.code}" if employee_id else ""
    return pdf, f"payslips-{view.run.month:%Y-%m}{who}.pdf"
