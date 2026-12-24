"""HTTP routes of the Invoicing & Payroll app itself (``services``)."""

from datetime import date
from typing import cast
from uuid import UUID

from django.http import HttpRequest
from ninja import Field, Router, Schema, Status

from fcp.core.api.permissions import AUTHENTICATED, requires
from fcp.modules.identity.api import User
from fcp.modules.tenancy.api import workspace_ctx

from . import services

router = Router(tags=["invoicepay"])
BASE = "/w/{slug}/entities/{uuid:entity_id}"


class CompanyIn(Schema):
    name: str = Field(min_length=1, max_length=200)
    registration_no: str = Field(default="", max_length=64)
    vat_no: str = Field(default="", max_length=20)
    address: str = Field(default="", max_length=500)
    email: str = Field(default="", max_length=200)
    phone: str = Field(default="", max_length=40)
    bank_name: str = Field(default="", max_length=100)
    iban: str = Field(default="", max_length=42)


class CompanyOut(Schema):
    slug: str
    entity_id: UUID


@router.post("/companies", response={201: CompanyOut})
@requires(AUTHENTICATED)
def set_up_company(request: HttpRequest, payload: CompanyIn) -> Status[CompanyOut]:
    """Create a company ready for its first invoice and pay run; the caller becomes its owner."""
    user = cast(User, request.user)
    ctx, entity_id = services.set_up_company(user, services.CompanyInput(**payload.dict()))
    return Status(201, CompanyOut(slug=ctx.tenant.slug, entity_id=entity_id))


class BalanceOut(Schema):
    invoice_id: UUID
    number: str
    customer_name: str
    issue_date: date
    due_date: date | None
    gross: str
    paid: str
    open: str
    pending: str


@router.get(f"{BASE}/invoice-balances", response=list[BalanceOut])
@requires("registers.counterparty.read")
def invoice_balances(request: HttpRequest, slug: str, entity_id: UUID) -> list[BalanceOut]:
    """What is still owed on each issued invoice on credit."""
    ctx = workspace_ctx(request, slug, entity_id)
    return [
        BalanceOut(
            invoice_id=b.invoice.id, number=b.invoice.number,
            customer_name=b.invoice.snapshot["customer"]["name"],
            issue_date=b.invoice.issue_date, due_date=b.invoice.due_date,
            gross=f"{b.invoice.gross:.2f}", paid=f"{b.paid:.2f}", open=f"{b.open_amount:.2f}",
            pending=f"{b.pending:.2f}",
        )
        for b in services.balances(ctx, entity_id)
    ]  # fmt: skip


class PaymentIn(Schema):
    bank_account_id: UUID
    paid_on: date
    amount: str = Field(pattern=r"^\d{1,15}(\.\d{1,2})?$")


class FinishedOut(Schema):
    entry_id: UUID
    status: str


@router.post(f"{BASE}/invoices/{{uuid:invoice_id}}/payments", response={201: FinishedOut})
@requires("ledger.entry.create")
def record_invoice_payment(
    request: HttpRequest, slug: str, entity_id: UUID, invoice_id: UUID, payload: PaymentIn
) -> Status[FinishedOut]:
    """Record a customer's payment of an invoice, in full or in part."""
    ctx = workspace_ctx(request, slug, entity_id)
    entry = services.record_payment(
        ctx, entity_id, invoice_id, bank_account_id=payload.bank_account_id,
        paid_on=payload.paid_on, amount=payload.amount,
    )  # fmt: skip
    return Status(201, FinishedOut(entry_id=entry.id, status=entry.status))


@router.post(f"{BASE}/journal-entries/{{uuid:entry_id}}/finish", response=FinishedOut)
@requires("ledger.entry.read")  # each step then checks its own permission
def finish_journal_entry(
    request: HttpRequest, slug: str, entity_id: UUID, entry_id: UUID
) -> FinishedOut:
    """Send, approve and post an entry, as far as the caller may."""
    ctx = workspace_ctx(request, slug, entity_id)
    entry = services.finish(ctx, entity_id, entry_id)
    return FinishedOut(entry_id=entry.id, status=entry.status)
