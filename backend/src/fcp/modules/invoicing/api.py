"""Sales invoices (#267): public interface and HTTP routes.

Customers & suppliers → Invoices: drafts with lines (net and VAT worked out), cash or on credit,
send for approval, approve (number and posted entry), PDF, credit note; and the company details
and logo the PDF shows.
"""

from datetime import date
from decimal import Decimal
from typing import Literal
from uuid import UUID

from django.http import HttpRequest, HttpResponse
from ninja import Field, File, Query, Router, Schema, Status, UploadedFile

from fcp.core.api.permissions import requires
from fcp.modules.audit_log.api import record as audit
from fcp.modules.tenancy.api import workspace_ctx

from . import pdf, services
from .models import Invoice

__all__ = ["Invoice", "SettingsInput", "invoice_list", "router", "save_invoice_settings"]

SettingsInput = services.SettingsInput
invoice_list = services.listing
save_invoice_settings = services.save_settings

router = Router(tags=["invoicing"])
BASE = "/w/{slug}/entities/{uuid:entity_id}"
AMOUNT = r"^\d{1,15}(\.\d{1,2})?$"
QUANTITY = r"^\d{1,9}(\.\d{1,3})?$"


class InvoiceLineIn(Schema):
    description: str = Field(max_length=300)
    quantity: str = Field(pattern=QUANTITY)
    unit_price: str = Field(pattern=AMOUNT)
    vat_code_id: str = Field(max_length=40)
    revenue_account_id: UUID


class InvoiceIn(Schema):
    issue_date: date
    customer_id: UUID
    customer_address: str = Field(default="", max_length=500)
    payment: Literal["CREDIT", "CASH"]
    cash_account_id: UUID | None = None
    notes: str = Field(default="", max_length=1000)
    lines: list[InvoiceLineIn] = Field(max_length=services.MAX_LINES)


class InvoiceLineOut(InvoiceLineIn):
    net: str
    vat: str


class InvoiceOut(Schema):
    id: UUID
    status: str
    number: str
    issue_date: date
    due_date: date | None
    customer_id: UUID
    customer_name: str
    customer_address: str
    payment: str
    cash_account_id: UUID | None
    notes: str
    net: str
    vat: str
    gross: str
    lines: list[InvoiceLineOut]
    entry_id: UUID | None
    prepared_by: str
    approved_by: str
    self_approved: bool
    rejection_reason: str
    credit_note_number: str
    credit_reason: str
    credit_entry_id: UUID | None


class ReasonIn(Schema):
    reason: str = Field(max_length=500)


class CreditIn(ReasonIn):
    on: date | None = None


class InvoiceSettingsIO(Schema):
    address: str = Field(default="", max_length=500)
    vat_no: str = Field(default="", max_length=30)
    phone: str = Field(default="", max_length=40)
    email: str = Field(default="", max_length=320)
    bank_name: str = Field(default="", max_length=120)
    iban: str = Field(default="", max_length=40)
    bic: str = Field(default="", max_length=11)
    footer: str = Field(default="", max_length=500)


class InvoiceSettingsOut(InvoiceSettingsIO):
    has_logo: bool


class PdfQuery(Schema):
    lang: Literal["en", "el"] = "en"


def _out(invoice: Invoice, names: dict[UUID, str]) -> InvoiceOut:
    def who(user: object) -> str:
        return getattr(user, "display_name", "") or getattr(user, "email", "") if user else ""

    customer = invoice.snapshot.get("customer", {}).get("name") if invoice.snapshot else None
    return InvoiceOut(
        id=invoice.id,
        status=invoice.status,
        number=invoice.number,
        issue_date=invoice.issue_date,
        due_date=invoice.due_date,
        customer_id=invoice.customer_id,
        customer_name=customer or names.get(invoice.customer_id, ""),
        customer_address=invoice.customer_address,
        payment=invoice.payment,
        cash_account_id=invoice.cash_account_id,
        notes=invoice.notes,
        net=f"{invoice.net:.2f}",
        vat=f"{invoice.vat:.2f}",
        gross=f"{invoice.gross:.2f}",
        lines=[
            InvoiceLineOut(
                description=ln.description,
                quantity=f"{ln.quantity.normalize():f}",
                unit_price=f"{ln.unit_price:.2f}",
                vat_code_id=ln.vat_code_id,
                revenue_account_id=ln.revenue_account_id,
                net=f"{ln.net:.2f}",
                vat=f"{ln.vat:.2f}",
            )
            for ln in invoice.lines.all()
        ],
        entry_id=invoice.entry_id,
        prepared_by=who(invoice.prepared_by),
        approved_by=who(invoice.approved_by),
        self_approved=invoice.self_approved,
        rejection_reason=invoice.rejection_reason,
        credit_note_number=invoice.credit_note_number,
        credit_reason=invoice.credit_reason,
        credit_entry_id=invoice.credit_entry_id,
    )


def _names(request: HttpRequest, slug: str, entity_id: UUID) -> dict[UUID, str]:
    from fcp.modules.registers.api import counterparty_list  # noqa: PLC0415

    ctx = workspace_ctx(request, slug, entity_id)
    return {p.id: p.name for p in counterparty_list(ctx, entity_id)}


def _input(payload: InvoiceIn) -> services.InvoiceInput:
    return services.InvoiceInput(
        issue_date=payload.issue_date,
        customer_id=payload.customer_id,
        payment=payload.payment,
        cash_account_id=payload.cash_account_id,
        customer_address=payload.customer_address,
        notes=payload.notes,
        lines=[
            services.LineInput(
                ln.description,
                Decimal(ln.quantity),
                Decimal(ln.unit_price),
                ln.vat_code_id,
                ln.revenue_account_id,
            )
            for ln in payload.lines
        ],
    )


@router.get(f"{BASE}/invoices", response=list[InvoiceOut])
@requires("ledger.entry.read")
def list_invoices(
    request: HttpRequest, slug: str, entity_id: UUID, status: str | None = None
) -> list[InvoiceOut]:
    ctx = workspace_ctx(request, slug, entity_id)
    names = _names(request, slug, entity_id)
    return [_out(i, names) for i in services.listing(ctx, entity_id, status)]


@router.post(f"{BASE}/invoices", response={201: InvoiceOut})
@requires("ledger.entry.create")
def create_invoice(
    request: HttpRequest, slug: str, entity_id: UUID, payload: InvoiceIn
) -> Status[InvoiceOut]:
    """A draft invoice. Nothing is numbered or posted until it is approved."""
    ctx = workspace_ctx(request, slug, entity_id)
    made = services.create_draft(ctx, entity_id, _input(payload))
    return Status(201, _out(made, _names(request, slug, entity_id)))


@router.get(f"{BASE}/invoices/{{uuid:invoice_id}}", response=InvoiceOut)
@requires("ledger.entry.read")
def get_invoice(request: HttpRequest, slug: str, entity_id: UUID, invoice_id: UUID) -> InvoiceOut:
    ctx = workspace_ctx(request, slug, entity_id)
    return _out(services.get(ctx, entity_id, invoice_id), _names(request, slug, entity_id))


@router.put(f"{BASE}/invoices/{{uuid:invoice_id}}", response=InvoiceOut)
@requires("ledger.entry.create")
def update_invoice(
    request: HttpRequest, slug: str, entity_id: UUID, invoice_id: UUID, payload: InvoiceIn
) -> InvoiceOut:
    ctx = workspace_ctx(request, slug, entity_id)
    changed = services.update_draft(ctx, entity_id, invoice_id, _input(payload))
    return _out(changed, _names(request, slug, entity_id))


@router.delete(f"{BASE}/invoices/{{uuid:invoice_id}}", response={204: None})
@requires("ledger.entry.create")
def delete_invoice(
    request: HttpRequest, slug: str, entity_id: UUID, invoice_id: UUID
) -> Status[None]:
    ctx = workspace_ctx(request, slug, entity_id)
    services.delete_draft(ctx, entity_id, invoice_id)
    return Status(204, None)


@router.post(f"{BASE}/invoices/{{uuid:invoice_id}}/submit", response=InvoiceOut)
@requires("ledger.entry.create")
def submit_invoice(
    request: HttpRequest, slug: str, entity_id: UUID, invoice_id: UUID
) -> InvoiceOut:
    ctx = workspace_ctx(request, slug, entity_id)
    return _out(services.submit(ctx, entity_id, invoice_id), _names(request, slug, entity_id))


@router.post(f"{BASE}/invoices/{{uuid:invoice_id}}/approve", response=InvoiceOut)
@requires("ledger.entry.approve")
def approve_invoice(
    request: HttpRequest, slug: str, entity_id: UUID, invoice_id: UUID
) -> InvoiceOut:
    """Issue the invoice: the next number, its fixed details and its posted entry (cash or on
    credit). A draft can be approved directly only in a one-person workspace."""
    ctx = workspace_ctx(request, slug, entity_id)
    return _out(services.approve(ctx, entity_id, invoice_id), _names(request, slug, entity_id))


@router.post(f"{BASE}/invoices/{{uuid:invoice_id}}/reject", response=InvoiceOut)
@requires("ledger.entry.approve")
def reject_invoice(
    request: HttpRequest, slug: str, entity_id: UUID, invoice_id: UUID, payload: ReasonIn
) -> InvoiceOut:
    ctx = workspace_ctx(request, slug, entity_id)
    sent_back = services.reject(ctx, entity_id, invoice_id, payload.reason)
    return _out(sent_back, _names(request, slug, entity_id))


@router.post(f"{BASE}/invoices/{{uuid:invoice_id}}/credit", response=InvoiceOut)
@requires("ledger.entry.approve")
def credit_invoice(
    request: HttpRequest, slug: str, entity_id: UUID, invoice_id: UUID, payload: CreditIn
) -> InvoiceOut:
    """A credit note for the whole invoice (CN-YYYY-NNNN): its entry is reversed, with the
    reason; the invoice itself never changes."""
    ctx = workspace_ctx(request, slug, entity_id)
    credited = services.credit(ctx, entity_id, invoice_id, reason=payload.reason, on=payload.on)
    return _out(credited, _names(request, slug, entity_id))


@router.get(f"{BASE}/invoices/{{uuid:invoice_id}}/pdf")
@requires("ledger.entry.read")
def invoice_pdf(
    request: HttpRequest, slug: str, entity_id: UUID, invoice_id: UUID, q: Query[PdfQuery]
) -> HttpResponse:
    """The invoice as a PDF (a draft is marked as not an invoice); audited."""
    ctx = workspace_ctx(request, slug, entity_id)
    invoice = services.get(ctx, entity_id, invoice_id)
    content = pdf.render(
        services.document(ctx, entity_id, invoice), q.lang, logo=services.logo_of(entity_id)
    )
    name = invoice.number or f"draft-{str(invoice.id)[:8]}"
    audit(
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="invoicing.pdf_downloaded",
        subject_type="invoice",
        subject_id=invoice.id,
        entity_id=entity_id,
        changes={"number": invoice.number, "status": invoice.status},
    )
    response = HttpResponse(content, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="invoice-{name}.pdf"'
    return response


def _settings_out(found: object) -> InvoiceSettingsOut:
    fields = {k: getattr(found, k, "") if found else "" for k in InvoiceSettingsIO.model_fields}
    return InvoiceSettingsOut(**fields, has_logo=bool(found and getattr(found, "logo", None)))


@router.get(f"{BASE}/invoice-settings", response=InvoiceSettingsOut)
@requires("ledger.entry.read")
def get_settings(request: HttpRequest, slug: str, entity_id: UUID) -> InvoiceSettingsOut:
    ctx = workspace_ctx(request, slug, entity_id)
    return _settings_out(services.settings_of(ctx, entity_id))


@router.put(f"{BASE}/invoice-settings", response=InvoiceSettingsOut)
@requires("ledger.settings.manage")
def put_settings(
    request: HttpRequest, slug: str, entity_id: UUID, payload: InvoiceSettingsIO
) -> InvoiceSettingsOut:
    """The company details the invoice PDF shows (address, VAT no., bank details, footer)."""
    ctx = workspace_ctx(request, slug, entity_id)
    return _settings_out(
        services.save_settings(ctx, entity_id, services.SettingsInput(**payload.dict()))
    )


@router.post(f"{BASE}/invoice-settings/logo", response=InvoiceSettingsOut)
@requires("ledger.settings.manage")
def put_logo(
    request: HttpRequest, slug: str, entity_id: UUID, file: File[UploadedFile]
) -> InvoiceSettingsOut:
    """A PNG or JPEG logo of at most 500 KB, shown at the top of every invoice."""
    ctx = workspace_ctx(request, slug, entity_id)
    content = file.read(services.MAX_LOGO + 1)
    return _settings_out(services.save_logo(ctx, entity_id, content))


@router.get(f"{BASE}/invoice-settings/logo")
@requires("ledger.entry.read")
def get_logo(request: HttpRequest, slug: str, entity_id: UUID) -> HttpResponse:
    ctx = workspace_ctx(request, slug, entity_id)
    found = services.settings_of(ctx, entity_id)
    if not found or not found.logo:
        return HttpResponse(status=404)
    response = HttpResponse(bytes(found.logo), content_type=found.logo_type)
    response["Cache-Control"] = "private, no-store"
    return response
