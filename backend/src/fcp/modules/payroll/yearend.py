"""Year end (#303): the annual payroll figures and an annual certificate per employee.

Both add up the year's live pay runs (not cancelled, their entries not reversed, rejected or
void), exactly as recorded; nothing is recalculated.

- **Annual figures** (a book: view, PDF, Excel, CSV): per employee, the year's totals of the
  monthly return figures with the number of months paid, and per month the pay run's totals with
  its entry and status, so the year can be checked against the monthly returns and payments.
  They are the figures for the employer's annual return (TD7).
- **Annual certificates** (PDF, en/el, one A4 page per employee): the figures for the employee's
  certificate of emoluments (TD63): emoluments by kind, contributions, GHS, PAYE and net pay.

Shown and exported only; nothing is submitted. The official forms' box numbers are not
reproduced: the current forms were not available to check (ADR-0083).
"""

import io
import json
from collections.abc import Iterable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from importlib import resources
from typing import Any
from uuid import UUID
from xml.sax.saxutils import escape

from fcp.core.errors import NotFoundError
from fcp.core.export import pdf_fonts
from fcp.core.export.book import Block, Book, Cell, Column, Lang, Section, amount_text
from fcp.modules.ledger.api import JournalEntry
from fcp.modules.tenancy.api import WorkspaceContext, get_entity

from .models import Employee, PayRun, PayRunLine
from .payslips import SMALL, pdf_table
from .reports import FIGURES, STATUS, TEXT, _totals
from .runs import RunView, run_views
from .services import READ

CERTIFICATE: dict[str, dict[str, str]] = json.loads(
    resources.files(__package__).joinpath("report_text.json").read_text("utf-8")
)["certificate"]
# The contributions' names, as on the payslips.
TEXT_C: dict[str, dict[str, str]] = {
    lang: texts["c"]
    for lang, texts in json.loads(
        resources.files(__package__).joinpath("report_text.json").read_text("utf-8")
    )["payslip"].items()
}
ZERO = Decimal("0.00")
POSTED = JournalEntry.Status.POSTED
EARNINGS = ("salary", "overtime", "bonus", "thirteenth")


def _month(day: date) -> str:
    return f"{day:%m/%Y}"


def year_views(ctx: WorkspaceContext, entity_id: UUID, year: int) -> list[RunView]:
    """The live pay runs of the year, by month."""
    found = list(
        PayRun.objects.filter(legal_entity_id=entity_id, month__year=year,
                              cancelled_at__isnull=True)
        .order_by("month").prefetch_related("lines__employee")
    )  # fmt: skip
    return sorted((v for v in run_views(found) if v.live), key=lambda v: v.run.month)


def _unposted(views: Iterable[RunView]) -> list[str]:
    return [_month(v.run.month) for v in views if v.entry_status != POSTED]


def _verified(views: list[RunView], t: dict[str, str]) -> str:
    ids = sorted({str(v.run.rules.get("id", "")) for v in views})
    text = t["verified"].format(rules=", ".join(ids))
    if not all(v.run.rules.get("verified") for v in views):
        text += " " + t["pending"]
    return text


# --- the annual figures -------------------------------------------------------------------------


def annual_figures(ctx: WorkspaceContext, entity_id: UUID, year: int, lang: Lang = "en") -> Book:
    """The year's payroll figures per employee and per month (see the module text)."""
    entity = get_entity(ctx, entity_id, READ)
    views = year_views(ctx, entity.id, year)
    if not views:
        raise NotFoundError(f"There are no pay runs for {year}.")
    t = TEXT[lang]
    keys = [key for key, *_ in FIGURES]
    at = keys.index("tic") + 1  # the months column follows the employee's numbers
    columns = [Column(t[key], kind, width) for key, kind, width, _ in FIGURES]
    columns.insert(at, Column(t["months"], "text", 14))
    columns[0] = Column(columns[0].header, "text", 16)  # also holds the month (MM/YYYY)
    amounts = [i for i, c in enumerate(columns) if c.kind == "amount"]

    def values(lines: list[PayRunLine]) -> list[Decimal]:
        out: list[Decimal] = []
        for _, kind, _, get in FIGURES:
            if kind == "amount":
                out.append(sum((v for ln in lines if isinstance(v := get(ln), Decimal)), ZERO))
        return out

    per_employee: dict[UUID, list[PayRunLine]] = {}
    for v in views:
        for ln in v.lines:
            per_employee.setdefault(ln.employee_id, []).append(ln)
    staff = sorted((lines[0].employee for lines in per_employee.values()), key=lambda e: e.code)
    rows: list[list[Cell]] = []
    for e in staff:
        lines = per_employee[e.id]
        rows.append([e.code, e.name, e.social_insurance_no, e.tax_id, str(len(lines)),
                     *values(lines)])  # fmt: skip
    by_month: list[list[Cell]] = []
    for v in views:
        entry = v.entry_ref or t["draft"]
        status = STATUS[lang].get(v.entry_status, "")
        by_month.append([_month(v.run.month), f"{entry} · {status}", None, None,
                         str(len(v.lines)), *values(v.lines)])  # fmt: skip
    note = t["annual_note"].format(posted=len(views) - len(_unposted(views)), count=len(views),
                                   verified=_verified(views, t))  # fmt: skip
    if unposted := _unposted(views):
        note += " " + t["unposted"].format(months=", ".join(unposted))
    employees = Section(t["annual_title"].format(year=year),
                        [Block(t["employees"], rows, _totals(rows, amounts))], note)  # fmt: skip
    months = Section(t["by_month"].format(year=year),
                     [Block(t["month"], by_month, _totals(by_month, amounts))],
                     t["month_note"])  # fmt: skip
    return Book(entity.legal_name, t["annual"], date(year, 1, 1), date(year, 12, 31), columns,
                [employees, months])  # fmt: skip


# --- the annual certificates --------------------------------------------------------------------


@dataclass
class Certificate:
    """One employee's year, added up from their pay run lines."""

    employee: Employee
    months: list[date] = field(default_factory=list)
    unposted: list[date] = field(default_factory=list)
    earnings: dict[str, Decimal] = field(default_factory=lambda: dict.fromkeys(EARNINGS, ZERO))
    gross: Decimal = ZERO
    benefits: Decimal = ZERO  # benefits in kind (#305)
    deductions: dict[str, Decimal] = field(default_factory=dict)  # employee contributions
    employer: dict[str, Decimal] = field(default_factory=dict)
    paye: Decimal = ZERO
    net: Decimal = ZERO
    rules: set[str] = field(default_factory=set)
    verified: bool = True

    def add(self, view: RunView, line: PayRunLine) -> None:
        self.months.append(view.run.month)
        if view.entry_status != POSTED:
            self.unposted.append(view.run.month)
        for key in EARNINGS:
            self.earnings[key] += getattr(line, key)
        self.gross += line.gross
        self.benefits += line.benefits
        for c in line.contributions:
            into = self.deductions if c["payer"] == "EMPLOYEE" else self.employer
            into[c["code"]] = into.get(c["code"], ZERO) + Decimal(c["amount"])
        self.paye += line.paye
        self.net += line.net
        self.rules.add(str(view.run.rules.get("id", "")))
        self.verified = self.verified and bool(view.run.rules.get("verified"))


def certificates(views: list[RunView], employee_id: UUID | None = None) -> list[Certificate]:
    found: dict[UUID, Certificate] = {}
    for v in views:
        for ln in v.lines:
            if employee_id is None or ln.employee_id == employee_id:
                found.setdefault(ln.employee_id, Certificate(ln.employee)).add(v, ln)
    return sorted(found.values(), key=lambda c: c.employee.code)


def to_pdf(
    entity_name: str, registration_no: str, year: int, certs: list[Certificate],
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
    t = CERTIFICATE[lang]
    names: dict[str, str] = TEXT_C[lang]
    small = ParagraphStyle("small", fontName=regular, fontSize=SMALL, leading=10,
                           textColor=colors.HexColor("#555555"))  # fmt: skip
    title_style = ParagraphStyle("title", fontName=bold, fontSize=15, leading=19)
    title = t["title"].format(year=year)

    def money(value: Decimal) -> str:
        return amount_text(value, lang)

    def table(rows: list[list[str]], widths: list[int], bold_rows: tuple[int, ...] = ()) -> Any:
        return pdf_table(rows, widths, bold_rows, regular, bold)

    story: list[Flowable] = []
    for i, c in enumerate(certs):
        if i:
            story.append(PageBreak())
        e = c.employee
        start = f"{e.started_on:%d/%m/%Y}"
        employed = (t["from_to"].format(start=start, end=f"{e.left_on:%d/%m/%Y}")
                    if e.left_on else t["to_date"].format(start=start))  # fmt: skip
        period = t["period"].format(first=_month(min(c.months)), last=_month(max(c.months)))
        story += [
            Paragraph(escape(title), title_style),
            Paragraph(escape(t["subtitle"]), small),
            Spacer(1, 3 * mm),
            table([[t["employer"], ""], [t["name"], entity_name],
                   [t["registration"], registration_no or "-"]], [60, 110]),
            Spacer(1, 3 * mm),
            table([[t["employee"], ""], [t["code"], e.code], [t["name"], e.name],
                   [t["si_no"], e.social_insurance_no or "-"], [t["tic"], e.tax_id or "-"],
                   [t["employed"], employed],
                   [t["months"].format(year=year), f"{len(c.months)} ({period})"]], [60, 110]),
        ]  # fmt: skip
        earnings = [[t["emoluments"], t["amount"]]]
        earnings += [[t[key], money(c.earnings[key])] for key in EARNINGS
                     if c.earnings[key] or key == "salary"]  # fmt: skip
        if c.benefits:
            earnings.append([t["benefits"], money(c.benefits)])
        earnings.append([t["gross"], money(c.gross + c.benefits)])
        deductions = [[t["deductions"], t["amount"]]]
        deductions += [[names.get(code, code), money(v)] for code, v in c.deductions.items()]
        deductions.append([t["paye"], money(c.paye)])
        deductions.append([t["total_deductions"], money(sum(c.deductions.values(), c.paye))])
        employer = [[t["employer_part"], t["amount"]]]
        employer += [[names.get(code, code), money(v)] for code, v in c.employer.items()]
        employer.append([t["total_employer"], money(sum(c.employer.values(), ZERO))])
        notes = [t["rules"].format(rules=", ".join(sorted(c.rules)))
                 + ("" if c.verified else " " + t["pending"])]  # fmt: skip
        if c.unposted:
            notes.append(t["unposted"].format(months=", ".join(_month(m) for m in c.unposted)))
        notes.append(t["footer"])
        story += [
            Spacer(1, 4 * mm), table(earnings, [110, 60], (len(earnings) - 1,)),
            Spacer(1, 4 * mm), table(deductions, [110, 60], (len(deductions) - 1,)),
            Spacer(1, 2 * mm), table([[t["net"], money(c.net)]], [110, 60], (0,)),
            Spacer(1, 4 * mm), table(employer, [110, 60], (len(employer) - 1,)),
            Spacer(1, 5 * mm),
            *[Paragraph(escape(n), small) for n in notes],
        ]  # fmt: skip

    stamp = f"{generated:%d/%m/%Y %H:%M}"

    def frame(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont(regular, 7)
        canvas.drawString(18 * mm, 9 * mm, f"{entity_name} · {title} · {stamp}")
        canvas.restoreState()

    buffer = io.BytesIO()
    doc = SimpleDocTemplate(buffer, pagesize=A4, leftMargin=20 * mm, rightMargin=20 * mm,
                            topMargin=18 * mm, bottomMargin=16 * mm, title=title)  # fmt: skip
    doc.build(story, onFirstPage=frame, onLaterPages=frame)
    return buffer.getvalue()


def certificates_pdf(
    ctx: WorkspaceContext, entity_id: UUID, year: int, *, employee_id: UUID | None = None,
    lang: Lang = "en", generated: datetime,
) -> tuple[bytes, str]:  # fmt: skip
    """The annual certificates of the year (or one employee's) as one PDF, and its file name."""
    entity = get_entity(ctx, entity_id, READ)
    certs = certificates(year_views(ctx, entity.id, year), employee_id)
    if not certs:
        raise NotFoundError(f"There are no pay runs for {year}"
                            + (" for this employee." if employee_id else "."))  # fmt: skip
    pdf = to_pdf(entity.legal_name, entity.registration_no, year, certs, lang,
                 generated=generated)  # fmt: skip
    who = f"-{certs[0].employee.code}" if employee_id else ""
    return pdf, f"certificates-{year}{who}.pdf"
