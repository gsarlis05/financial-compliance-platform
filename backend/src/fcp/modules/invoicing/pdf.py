"""The invoice as a PDF (#267): logo and company details, the customer, the lines, VAT by rate,
totals and how it is paid. A draft is marked as not an invoice; a credited invoice says so."""

import io
import json
from datetime import date
from decimal import Decimal
from importlib import resources
from typing import Any, Literal
from xml.sax.saxutils import escape

from fcp.core.export import pdf_fonts

Lang = Literal["en", "el"]
_TEXT: dict[str, dict[str, str]] = json.loads(
    resources.files(__package__).joinpath("pdf_text.json").read_text(encoding="utf-8")
)
# Page layout in points. ReportLab takes floats; these are sizes, never amounts.
BODY, LEADING = 9, 11.5  # fcp-lint: allow-float (PDF layout, not an amount)
RULE = 0.6  # fcp-lint: allow-float (PDF layout, not an amount)
WATERMARK = (0.85, 0.2, 0.2, 0.18)  # fcp-lint: allow-float (a colour: red, green, blue, alpha)


def _money(value: str | Decimal, lang: Lang) -> str:
    text = f"{Decimal(value):,.2f}"
    if lang == "el":
        text = text.replace(",", "\u2009").replace(".", ",").replace("\u2009", ".")
    return text


def _day(iso: str | date | None) -> str:
    if not iso:
        return ""
    d = iso if isinstance(iso, date) else date.fromisoformat(iso)
    return d.strftime("%d/%m/%Y")


def render(  # noqa: PLR0915 - one page laid out top to bottom
    doc: dict[str, Any], lang: Lang = "en", *, logo: bytes | None = None
) -> bytes:
    """``doc``: the invoice as ``services.document`` describes it."""
    from reportlab.lib import colors  # noqa: PLC0415 (only exports need ReportLab)
    from reportlab.lib.pagesizes import A4  # noqa: PLC0415
    from reportlab.lib.styles import ParagraphStyle  # noqa: PLC0415
    from reportlab.lib.units import mm  # noqa: PLC0415
    from reportlab.lib.utils import ImageReader  # noqa: PLC0415
    from reportlab.platypus import (  # noqa: PLC0415
        Flowable,
        Image,
        Paragraph,
        SimpleDocTemplate,
        Spacer,
        Table,
        TableStyle,
    )

    t = _TEXT[lang]
    regular, bold = pdf_fonts()
    normal = ParagraphStyle("n", fontName=regular, fontSize=BODY, leading=LEADING)
    strong = ParagraphStyle("b", parent=normal, fontName=bold)
    big = ParagraphStyle("big", fontName=bold, fontSize=18, leading=22, alignment=2)
    company, customer = doc["company"], doc["customer"]
    status = doc["status"]

    def para(text: str, style: Any = normal) -> Paragraph:
        return Paragraph(escape(text).replace("\n", "<br/>"), style)

    def frame(canvas: Any, d: Any) -> None:
        canvas.saveState()
        canvas.setFont(regular, 7)
        if company.get("footer"):
            canvas.drawString(18 * mm, 10 * mm, company["footer"][:150])
        canvas.drawRightString(d.pagesize[0] - 18 * mm, 10 * mm, f"{t['page']} {d.page}")
        if status in ("DRAFT", "SUBMITTED", "CREDITED"):
            canvas.setFont(bold, 46)
            canvas.setFillColor(colors.Color(*WATERMARK[:3], alpha=WATERMARK[3]))
            canvas.translate(d.pagesize[0] / 2, d.pagesize[1] / 2)
            canvas.rotate(35)
            word = t["credited"] if status == "CREDITED" else t["draft"].split(" ")[0]
            canvas.drawCentredString(0, 0, word)
        canvas.restoreState()

    buffer = io.BytesIO()
    pdf = SimpleDocTemplate(
        buffer,
        pagesize=A4,
        leftMargin=18 * mm,
        rightMargin=18 * mm,
        topMargin=16 * mm,
        bottomMargin=18 * mm,
        title=f"{company['name']} {doc['number'] or t['draft']}",
    )
    left: list[Any] = []
    if logo:
        reader = ImageReader(io.BytesIO(logo))
        width, height = reader.getSize()
        scale = min(50 * mm / width, 22 * mm / height)
        left.append(
            Image(io.BytesIO(logo), width=width * scale, height=height * scale, hAlign="LEFT")
        )
        left.append(Spacer(1, 2 * mm))
    left.append(para(company["name"], strong))
    details = [company.get("address", "")]
    if company.get("vat_no"):
        details.append(f"{t['vat_no']} {company['vat_no']}")
    if company.get("registration_no"):
        details.append(f"{t['reg_no']} {company['registration_no']}")
    details.append(" · ".join(x for x in (company.get("phone"), company.get("email")) if x))
    left.append(para("\n".join(x for x in details if x)))
    title = t["draft"] if status in ("DRAFT", "SUBMITTED") else t["invoice"]
    right = [Paragraph(escape(title), big), Spacer(1, 3 * mm)]
    meta = [[t["number"], doc["number"] or "-"], [t["date"], _day(doc["issue_date"])]]
    if doc.get("due_date") and doc["payment"] == "CREDIT":
        meta.append([t["due"], _day(doc["due_date"])])
    meta_table = Table(meta, colWidths=[32 * mm, 38 * mm], hAlign="RIGHT")
    meta_table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), regular, BODY),
                ("FONT", (1, 0), (1, 0), bold, BODY),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
            ]
        )
    )
    right.append(meta_table)
    header = Table([[left, right]], colWidths=[95 * mm, 79 * mm])
    header.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    bill = [para(t["bill_to"], strong), para(customer["name"], strong)]
    lines_to = [customer.get("address", "")]
    if customer.get("vat_no"):
        lines_to.append(f"{t['vat_no']} {customer['vat_no']}")
    if customer.get("country"):
        lines_to.append(customer["country"])
    bill.append(para("\n".join(x for x in lines_to if x)))
    story: list[Flowable] = [header, Spacer(1, 8 * mm), *bill, Spacer(1, 6 * mm)]

    rows: list[list[Any]] = [
        [t["description"], t["quantity"], t["unit_price"], t["vat_rate"], t["amount"]]
    ]
    for ln in doc["lines"]:
        rows.append(
            [
                para(ln["description"]),
                ln["quantity"],
                _money(ln["unit_price"], lang),
                ln["rate"] or ln["vat_code"],
                _money(ln["net"], lang),
            ]
        )
    table = Table(rows, colWidths=[92 * mm, 16 * mm, 26 * mm, 14 * mm, 26 * mm], repeatRows=1)
    table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), regular, BODY),
                ("FONT", (0, 0), (-1, 0), bold, BODY),
                ("LINEBELOW", (0, 0), (-1, 0), RULE, colors.black),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LINEBELOW", (0, -1), (-1, -1), RULE, colors.grey),
            ]
        )
    )
    story += [table, Spacer(1, 4 * mm)]

    vat_rows: list[list[Any]] = [[t["vat_summary"], t["rate"], t["net"], t["vat"]]]
    for row in doc["vat_by_code"]:
        vat_rows.append(
            [
                row["name"],
                row["rate"] or row["code"],
                _money(row["net"], lang),
                _money(row["vat"], lang),
            ]
        )
    vat_table = Table(vat_rows, colWidths=[48 * mm, 18 * mm, 22 * mm, 22 * mm])
    vat_table.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), regular, BODY - 1),
                ("FONT", (0, 0), (-1, 0), bold, BODY - 1),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("LINEBELOW", (0, 0), (-1, 0), RULE, colors.grey),
            ]
        )
    )
    currency = doc.get("currency", "EUR")
    totals = Table(
        [
            [t["subtotal"], _money(doc["net"], lang)],
            [t["vat"], _money(doc["vat"], lang)],
            [f"{t['total']} {currency}", _money(doc["gross"], lang)],
        ],
        colWidths=[34 * mm, 26 * mm],
    )
    totals.setStyle(
        TableStyle(
            [
                ("FONT", (0, 0), (-1, -1), regular, BODY),
                ("FONT", (0, 2), (-1, 2), bold, BODY + 1),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("LINEABOVE", (0, 2), (-1, 2), RULE, colors.black),
            ]
        )
    )
    bottom = Table([[vat_table, totals]], colWidths=[114 * mm, 60 * mm])
    bottom.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story += [bottom, Spacer(1, 6 * mm)]

    paid = (
        t["cash"]
        if doc["payment"] == "CASH"
        else t["credit"].replace("{due}", _day(doc["due_date"]))
    )
    story.append(para(paid, strong))
    bank = [
        f"{t['bank']}: {company['bank_name']}" if company.get("bank_name") else "",
        f"{t['iban']}: {company['iban']}" if company.get("iban") else "",
        f"{t['bic']}: {company['bic']}" if company.get("bic") else "",
    ]
    if doc["payment"] == "CREDIT" and any(bank):
        story.append(para("   ".join(x for x in bank if x)))
    if doc.get("notes"):
        story += [Spacer(1, 3 * mm), para(t["notes"], strong), para(doc["notes"])]
    if doc.get("credit_note"):
        cn = doc["credit_note"]
        story += [
            Spacer(1, 4 * mm),
            para(
                t["credit_note"]
                .replace("{number}", cn["number"])
                .replace("{date}", _day(cn["date"]))
                .replace("{reason}", cn["reason"]),
                strong,
            ),
        ]
    pdf.build(story, onFirstPage=frame, onLaterPages=frame)
    return buffer.getvalue()
