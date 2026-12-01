"""Sales invoices (#267): drafts, approval (numbering and posting), credit notes, company details.

- **Lines:** net = quantity x unit price and VAT = net x the code's rate on the invoice date
  (with the entity's corrections), each rounded half up to the cent. Codes that one invoice line
  cannot express (reverse charge, import VAT, settlement) are refused.
- **Cash or on credit:** on credit, the customer's receivable is debited (with the invoice number
  and the due date from the customer's payment terms); cash, the bank or cash account chosen on
  the invoice is debited. Revenue (per line, on its account and VAT code) and output VAT (per
  code) are credited.
- **Approval:** the next number of an unbroken yearly sequence (INV-2026-0001), the details fixed
  in a snapshot, and the entry posted through the ledger: prepared by the person who prepared the
  invoice and approved by the approver (someone else, unless the workspace is one-person).
- **Credit note:** the whole invoice is reversed with a reason (CN-2026-0001); the entry is
  reversed, never edited.
"""

import io
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Any
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from fcp.core.errors import ConflictError, NotFoundError, ValidationFailedError
from fcp.modules.audit_log.api import record as audit
from fcp.modules.ledger import api as ledger
from fcp.modules.registers import api as registers
from fcp.modules.tenancy.api import WorkspaceContext, get_entity, self_approval_allowed

from .models import Invoice, InvoiceLine, InvoiceSettings, NumberCounter

PREPARE = "ledger.entry.create"
APPROVE = "ledger.entry.approve"
READ = "ledger.entry.read"
MANAGE = "ledger.settings.manage"
CENT = Decimal("0.01")
MAX_LINES = 100
LOGO_TYPES = {b"\x89PNG\r\n\x1a\n": "image/png", b"\xff\xd8\xff": "image/jpeg"}
MAX_LOGO = 500_000
NOT_ON_INVOICES = {"REVERSE_CHARGE", "SETTLEMENT"}
Status = Invoice.Status


def _cents(value: Decimal) -> Decimal:
    return value.quantize(CENT, ROUND_HALF_UP)


def line_figures(
    quantity: Decimal, unit_price: Decimal, rate: Decimal | None
) -> tuple[Decimal, Decimal]:
    """(net, VAT) of a line, each rounded half up to the cent."""
    net = _cents(quantity * unit_price)
    return net, _cents(net * rate) if rate else Decimal("0.00")


@dataclass(frozen=True)
class LineInput:
    description: str
    quantity: Decimal
    unit_price: Decimal
    vat_code_id: str
    revenue_account_id: UUID


@dataclass(frozen=True)
class InvoiceInput:
    issue_date: date
    customer_id: UUID
    payment: str
    lines: list[LineInput]
    cash_account_id: UUID | None = None
    customer_address: str = ""
    notes: str = ""


@dataclass
class _Problems:
    errors: dict[str, list[str]] = field(default_factory=dict)

    def add(self, key: str, message: str) -> None:
        self.errors.setdefault(key, []).append(message)

    def raise_if_any(self) -> None:
        if self.errors:
            first = next(iter(self.errors.values()))[0]
            raise ValidationFailedError(
                f"The invoice is not complete: {first}", field_errors=self.errors
            )


def _get(
    ctx: WorkspaceContext, entity_id: UUID, invoice_id: UUID, permission: str, *, lock: bool = False
) -> Invoice:
    entity = get_entity(ctx, entity_id, permission)
    rows = Invoice.objects.filter(legal_entity=entity, id=invoice_id)
    found = (rows.select_for_update() if lock else rows).first()
    if found is None:
        raise NotFoundError("Invoice not found.")
    return found


def _customer(ctx: WorkspaceContext, entity_id: UUID, customer_id: UUID) -> Any:
    for party in registers.counterparty_list(ctx, entity_id, kind="CUSTOMER"):
        if party.id == customer_id:
            return party
    return None


def _check(  # noqa: PLR0912 - every rule of a draft, in reading order
    ctx: WorkspaceContext, entity_id: UUID, data: InvoiceInput
) -> list[tuple[Decimal, Decimal]]:
    """Every rule of a draft; the figures of each line when they pass."""
    problems = _Problems()
    party = _customer(ctx, entity_id, data.customer_id)
    if party is None or party.status != "ACTIVE":
        problems.add("customer_id", "Choose an active customer.")
    if data.payment not in Invoice.Payment.values:
        problems.add("payment", "Choose cash or on credit.")
    accounts = {a.id: a for a in ledger.account_list(ctx, entity_id)}
    if data.payment == Invoice.Payment.CASH:
        cash = accounts.get(data.cash_account_id) if data.cash_account_id else None
        if (
            cash is None
            or cash.type != "ASSET"
            or cash.control_type
            or cash.vat_role
            or not cash.is_postable
            or cash.status != "ACTIVE"
        ):
            problems.add("cash_account_id", "Choose the bank or cash account that received it.")
    if not data.lines:
        problems.add("lines", "Add at least one line.")
    if len(data.lines) > MAX_LINES:
        problems.add("lines", f"An invoice has at most {MAX_LINES} lines.")
    figures = []
    for i, ln in enumerate(data.lines):
        key = f"lines.{i}"
        if not ln.description.strip():
            problems.add(f"{key}.description", "Describe what was sold.")
        if ln.quantity <= 0:
            problems.add(f"{key}.quantity", "The quantity is more than zero.")
        if ln.unit_price < 0:
            problems.add(f"{key}.unit_price", "The price is zero or more.")
        account = accounts.get(ln.revenue_account_id)
        if (
            account is None
            or account.type != "INCOME"
            or not account.is_postable
            or (account.status != "ACTIVE")
        ):
            problems.add(f"{key}.revenue_account_id", "Choose an income account.")
        code = ledger.vat_code_on(entity_id, ln.vat_code_id, data.issue_date)
        if code is None:
            problems.add(f"{key}.vat_code_id", "Choose a VAT code valid on the invoice date.")
        elif code.treatment in NOT_ON_INVOICES or code.category == "IMPORT":
            problems.add(f"{key}.vat_code_id", f"{code.code} cannot be used on a sales invoice.")
        figures.append(line_figures(ln.quantity, ln.unit_price, code.rate if code else None))
    if figures and sum((n + v for n, v in figures), Decimal(0)) <= 0:
        problems.add("lines", "The invoice total is more than zero.")
    problems.raise_if_any()
    return figures


def _write_lines(
    ctx: WorkspaceContext,
    invoice: Invoice,
    data: InvoiceInput,
    figures: list[tuple[Decimal, Decimal]],
) -> None:
    invoice.lines.all().delete()
    InvoiceLine.objects.bulk_create(
        [
            InvoiceLine(
                tenant=ctx.tenant,
                legal_entity_id=invoice.legal_entity_id,
                invoice=invoice,
                position=i,
                description=ln.description.strip()[:300],
                quantity=ln.quantity,
                unit_price=ln.unit_price,
                vat_code_id=ln.vat_code_id,
                revenue_account_id=ln.revenue_account_id,
                net=net,
                vat=vat,
            )
            for i, (ln, (net, vat)) in enumerate(zip(data.lines, figures, strict=True))
        ]
    )
    invoice.net = sum((net for net, _ in figures), Decimal(0))
    invoice.vat = sum((vat for _, vat in figures), Decimal(0))
    invoice.gross = invoice.net + invoice.vat


def _apply(invoice: Invoice, data: InvoiceInput) -> None:
    invoice.issue_date = data.issue_date
    invoice.customer_id = data.customer_id
    invoice.customer_address = data.customer_address.strip()[:500]
    invoice.payment = data.payment
    invoice.cash_account_id = data.cash_account_id if data.payment == "CASH" else None
    invoice.notes = data.notes.strip()[:1000]


def _audit(ctx: WorkspaceContext, invoice: Invoice, action: str, **changes: Any) -> None:
    audit(
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action=f"invoicing.{action}",
        subject_type="invoice",
        subject_id=invoice.id,
        entity_id=invoice.legal_entity_id,
        changes={"number": invoice.number, "status": invoice.status, **changes},
    )


@transaction.atomic
def create_draft(ctx: WorkspaceContext, entity_id: UUID, data: InvoiceInput) -> Invoice:
    entity = get_entity(ctx, entity_id, PREPARE)
    figures = _check(ctx, entity_id, data)
    invoice = Invoice(tenant=ctx.tenant, legal_entity=entity, prepared_by=ctx.user)
    _apply(invoice, data)
    invoice.save()
    _write_lines(ctx, invoice, data, figures)
    invoice.save()
    _audit(ctx, invoice, "draft_created", gross=str(invoice.gross))
    return invoice


@transaction.atomic
def update_draft(
    ctx: WorkspaceContext, entity_id: UUID, invoice_id: UUID, data: InvoiceInput
) -> Invoice:
    invoice = _get(ctx, entity_id, invoice_id, PREPARE, lock=True)
    if invoice.status != Status.DRAFT:
        raise ConflictError(
            "Only a draft can be changed; an issued invoice is corrected by a credit note."
        )
    figures = _check(ctx, entity_id, data)
    _apply(invoice, data)
    _write_lines(ctx, invoice, data, figures)
    invoice.rejection_reason = ""
    invoice.save()
    _audit(ctx, invoice, "draft_updated", gross=str(invoice.gross))
    return invoice


@transaction.atomic
def delete_draft(ctx: WorkspaceContext, entity_id: UUID, invoice_id: UUID) -> None:
    invoice = _get(ctx, entity_id, invoice_id, PREPARE, lock=True)
    if invoice.status != Status.DRAFT:
        raise ConflictError("Only a draft can be deleted.")
    _audit(ctx, invoice, "draft_deleted")
    invoice.delete()


def _as_input(invoice: Invoice) -> InvoiceInput:
    return InvoiceInput(
        issue_date=invoice.issue_date,
        customer_id=invoice.customer_id,
        payment=invoice.payment,
        cash_account_id=invoice.cash_account_id,
        customer_address=invoice.customer_address,
        notes=invoice.notes,
        lines=[
            LineInput(
                ln.description, ln.quantity, ln.unit_price, ln.vat_code_id, ln.revenue_account_id
            )
            for ln in invoice.lines.all()
        ],
    )


@transaction.atomic
def submit(ctx: WorkspaceContext, entity_id: UUID, invoice_id: UUID) -> Invoice:
    invoice = _get(ctx, entity_id, invoice_id, PREPARE, lock=True)
    if invoice.status != Status.DRAFT:
        raise ConflictError("Only a draft can be sent for approval.")
    _check(ctx, entity_id, _as_input(invoice))
    invoice.status = Status.SUBMITTED
    invoice.submitted_at = timezone.now()
    invoice.save()
    _audit(ctx, invoice, "submitted")
    return invoice


@transaction.atomic
def reject(ctx: WorkspaceContext, entity_id: UUID, invoice_id: UUID, reason: str) -> Invoice:
    invoice = _get(ctx, entity_id, invoice_id, APPROVE, lock=True)
    if invoice.status != Status.SUBMITTED:
        raise ConflictError("Only an invoice waiting for approval can be sent back.")
    if not reason.strip():
        raise ValidationFailedError(
            "Say why it is sent back.", field_errors={"reason": ["required"]}
        )
    invoice.status = Status.DRAFT
    invoice.rejection_reason = reason.strip()[:500]
    invoice.save()
    _audit(ctx, invoice, "rejected", reason=invoice.rejection_reason)
    return invoice


def _next_number(ctx: WorkspaceContext, entity_id: UUID, kind: str, year: int) -> str:
    counter, _ = NumberCounter.objects.select_for_update().get_or_create(
        legal_entity_id=entity_id, kind=kind, year=year, defaults={"tenant": ctx.tenant}
    )
    counter.last += 1
    counter.save(update_fields=["last"])
    return f"{kind}-{year}-{counter.last:04d}"


def _settings(entity_id: UUID) -> InvoiceSettings | None:
    return InvoiceSettings.objects.filter(legal_entity_id=entity_id).first()


def _snapshot(
    ctx: WorkspaceContext, entity_id: UUID, invoice: Invoice, party: Any
) -> dict[str, Any]:
    entity = get_entity(ctx, entity_id, READ)
    found = _settings(entity_id)
    company = {"name": entity.legal_name, "registration_no": entity.registration_no}
    if found:
        company |= {
            k: getattr(found, k)
            for k in ("address", "vat_no", "phone", "email", "bank_name", "iban", "bic", "footer")
        }
    rates: dict[str, dict[str, str]] = {}
    lines = []
    for ln in invoice.lines.all():
        code = ledger.vat_code_on(entity_id, ln.vat_code_id, invoice.issue_date)
        assert code is not None  # noqa: S101 - checked when sent and when approved
        rate = f"{code.rate * 100:.2f}".rstrip("0").rstrip(".") + "%" if code.rate else ""
        row = rates.setdefault(
            ln.vat_code_id,
            {"code": code.code, "name": code.name, "rate": rate, "net": "0", "vat": "0"},
        )
        row["net"] = str(Decimal(row["net"]) + ln.net)
        row["vat"] = str(Decimal(row["vat"]) + ln.vat)
        lines.append(
            {
                "description": ln.description,
                "quantity": format(ln.quantity.normalize(), "f"),
                "unit_price": str(ln.unit_price),
                "vat_code": code.code,
                "rate": rate,
                "net": str(ln.net),
                "vat": str(ln.vat),
            }
        )
    return {
        "company": company,
        "customer": {
            "code": party.code,
            "name": party.name,
            "vat_no": party.vat_no,
            "country": party.country,
            "address": invoice.customer_address,
        },
        "lines": lines,
        "vat_by_code": list(rates.values()),
        "currency": entity.functional_currency,
    }


def _entry(entity_id: UUID, ctx: WorkspaceContext, invoice: Invoice) -> ledger.EntryInput:
    accounts = ledger.account_list(ctx, entity_id)
    usable = [a for a in accounts if a.is_postable and a.status == "ACTIVE"]
    output = next((a for a in usable if a.vat_role == "OUTPUT"), None)
    ref, text = invoice.number, f"Invoice {invoice.number}"
    lines: list[ledger.LineInput] = []
    if invoice.payment == Invoice.Payment.CREDIT:
        receivable = next((a for a in usable if a.control_type == "RECEIVABLE"), None)
        if receivable is None:
            raise ConflictError("The chart has no receivables account for invoices on credit.")
        lines.append(
            ledger.LineInput(
                account_id=receivable.id,
                debit=f"{invoice.gross:.2f}",
                counterparty_id=invoice.customer_id,
                reference=ref,
                due_date=invoice.due_date,
                memo=text,
            )
        )
    else:
        assert invoice.cash_account_id is not None  # noqa: S101 - checked
        lines.append(
            ledger.LineInput(
                account_id=invoice.cash_account_id,
                debit=f"{invoice.gross:.2f}",
                reference=ref,
                memo=text,
            )
        )
    vat_by_code: dict[str, Decimal] = defaultdict(Decimal)
    for ln in invoice.lines.all():
        lines.append(
            ledger.LineInput(
                account_id=ln.revenue_account_id,
                credit=f"{ln.net:.2f}",
                vat_code_id=ln.vat_code_id,
                reference=ref,
                memo=ln.description[:300],
            )
        )
        vat_by_code[ln.vat_code_id] += ln.vat
    for code_id, amount in vat_by_code.items():
        if not amount:
            continue
        if output is None:
            raise ConflictError("The chart has no output VAT account.")
        lines.append(
            ledger.LineInput(
                account_id=output.id,
                credit=f"{amount:.2f}",
                vat_code_id=code_id,
                reference=ref,
                memo=text,
            )
        )
    return ledger.EntryInput(
        accounting_date=invoice.issue_date,
        document_date=invoice.issue_date,
        description=f"{text} · {invoice.snapshot['customer']['name']}",
        lines=lines,
    )


@transaction.atomic
def approve(ctx: WorkspaceContext, entity_id: UUID, invoice_id: UUID) -> Invoice:
    """Issue the invoice: its number, its fixed details and its posted entry, all at once. A
    draft can be approved at once only in a one-person workspace."""
    invoice = _get(ctx, entity_id, invoice_id, APPROVE, lock=True)
    own = invoice.prepared_by_id == ctx.user.id
    if own and not self_approval_allowed(ctx):
        raise ConflictError(
            "You prepared this invoice, so someone else must approve it (segregation of duties)."
        )
    if invoice.status == Status.DRAFT and not own:
        raise ConflictError("The invoice must be sent for approval first.")
    if invoice.status not in (Status.DRAFT, Status.SUBMITTED):
        raise ConflictError("This invoice is already issued.")
    data = _as_input(invoice)
    _check(ctx, entity_id, data)
    party = _customer(ctx, entity_id, invoice.customer_id)
    invoice.number = _next_number(ctx, entity_id, "INV", invoice.issue_date.year)
    terms = party.payment_terms_days if invoice.payment == Invoice.Payment.CREDIT else 0
    invoice.due_date = invoice.issue_date + timedelta(days=terms)
    invoice.snapshot = _snapshot(ctx, entity_id, invoice, party)
    posted = ledger.post_approved_document(
        ctx, entity_id, _entry(entity_id, ctx, invoice), prepared_by=invoice.prepared_by
    )
    invoice.entry_id = posted.id
    invoice.status = Status.ISSUED
    invoice.approved_by, invoice.approved_at, invoice.self_approved = ctx.user, timezone.now(), own
    invoice.submitted_at = invoice.submitted_at or invoice.approved_at
    invoice.save()
    _audit(
        ctx,
        invoice,
        "issued",
        entry_id=str(posted.id),
        entry_ref=posted.ref,
        gross=str(invoice.gross),
        self_approved=own,
    )
    return invoice


@transaction.atomic
def credit(
    ctx: WorkspaceContext, entity_id: UUID, invoice_id: UUID, *, reason: str, on: date | None = None
) -> Invoice:
    """A credit note for the whole invoice: its entry is reversed with the reason."""
    invoice = _get(ctx, entity_id, invoice_id, APPROVE, lock=True)
    if invoice.status != Status.ISSUED or invoice.entry_id is None:
        raise ConflictError("Only an issued invoice can be credited.")
    if not reason.strip():
        raise ValidationFailedError(
            "Give the reason for the credit note.", field_errors={"reason": ["required"]}
        )
    day = on or timezone.localdate()
    if day < invoice.issue_date:
        raise ValidationFailedError(
            "A credit note cannot be dated before its invoice.",
            field_errors={"on": ["before the invoice"]},
        )
    invoice.credit_note_number = _next_number(ctx, entity_id, "CN", day.year)
    reversal = ledger.reverse_approved_document(
        ctx,
        entity_id,
        invoice.entry_id,
        reason=f"Credit note {invoice.credit_note_number}: {reason.strip()}"[:500],
        reversal_date=day,
        prepared_by=invoice.prepared_by,
    )
    invoice.status = Status.CREDITED
    invoice.credit_reason = reason.strip()[:500]
    invoice.credited_at = timezone.now()
    invoice.credit_entry_id = reversal.id
    invoice.snapshot = {
        **invoice.snapshot,
        "credit_note": {
            "number": invoice.credit_note_number,
            "date": day.isoformat(),
            "reason": invoice.credit_reason,
        },
    }
    invoice.save()
    _audit(
        ctx,
        invoice,
        "credited",
        credit_note=invoice.credit_note_number,
        reason=invoice.credit_reason,
        entry_id=str(reversal.id),
    )
    return invoice


def get(ctx: WorkspaceContext, entity_id: UUID, invoice_id: UUID) -> Invoice:
    return _get(ctx, entity_id, invoice_id, READ)


def listing(ctx: WorkspaceContext, entity_id: UUID, status: str | None = None) -> list[Invoice]:
    entity = get_entity(ctx, entity_id, READ)
    rows = Invoice.objects.filter(legal_entity=entity).prefetch_related("lines")
    if status:
        rows = rows.filter(status=status)
    return list(rows.order_by("-issue_date", "-created_at")[:500])


# --- company details on the invoice ----------------------------------------------------------


@dataclass(frozen=True)
class SettingsInput:
    address: str = ""
    vat_no: str = ""
    phone: str = ""
    email: str = ""
    bank_name: str = ""
    iban: str = ""
    bic: str = ""
    footer: str = ""


def settings_of(ctx: WorkspaceContext, entity_id: UUID) -> InvoiceSettings | None:
    get_entity(ctx, entity_id, READ)
    return _settings(entity_id)


@transaction.atomic
def save_settings(ctx: WorkspaceContext, entity_id: UUID, data: SettingsInput) -> InvoiceSettings:
    entity = get_entity(ctx, entity_id, MANAGE)
    found = _settings(entity_id) or InvoiceSettings(tenant=ctx.tenant, legal_entity=entity)
    for key, value in data.__dict__.items():
        setattr(found, key, value.strip())
    found.iban = found.iban.replace(" ", "").upper()
    found.updated_by = ctx.user
    found.save()
    audit(
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="invoicing.settings_saved",
        subject_type="legal_entity",
        subject_id=entity.id,
        entity_id=entity.id,
        changes=dict(data.__dict__),
    )
    return found


@transaction.atomic
def save_logo(ctx: WorkspaceContext, entity_id: UUID, content: bytes) -> InvoiceSettings:
    """A PNG or JPEG logo of at most 500 KB, checked by its content (not its name)."""
    entity = get_entity(ctx, entity_id, MANAGE)
    kind = next((t for magic, t in LOGO_TYPES.items() if content.startswith(magic)), None)
    if kind is None:
        raise ValidationFailedError(
            "The logo must be a PNG or JPEG image.", field_errors={"file": ["not PNG or JPEG"]}
        )
    if len(content) > MAX_LOGO:
        raise ValidationFailedError(
            "The logo must be at most 500 KB.", field_errors={"file": ["too large"]}
        )
    from PIL import Image  # noqa: PLC0415 (only the logo needs Pillow)

    try:
        with Image.open(io.BytesIO(content)) as image:
            image.verify()
    except Exception as exc:
        raise ValidationFailedError(
            "The image cannot be read.", field_errors={"file": ["unreadable"]}
        ) from exc
    found = _settings(entity_id) or InvoiceSettings(
        tenant=ctx.tenant, legal_entity=entity, updated_by=ctx.user
    )
    found.logo, found.logo_type, found.updated_by = content, kind, ctx.user
    found.save()
    audit(
        tenant_id=ctx.tenant.id,
        actor_user_id=ctx.user.id,
        action="invoicing.logo_saved",
        subject_type="legal_entity",
        subject_id=entity.id,
        entity_id=entity.id,
        changes={"type": kind, "bytes": len(content)},
    )
    return found


def document(ctx: WorkspaceContext, entity_id: UUID, invoice: Invoice) -> dict[str, Any]:
    """The invoice as its PDF shows it: the fixed snapshot once issued; for a draft, the details
    as they would be today (marked as a draft)."""
    if invoice.status in (Status.ISSUED, Status.CREDITED):
        snap = invoice.snapshot
    else:
        party = _customer(ctx, entity_id, invoice.customer_id)
        if party is None:
            raise ConflictError("The invoice's customer no longer exists.")
        snap = _snapshot(ctx, entity_id, invoice, party)
    return {
        **snap,
        "status": invoice.status,
        "number": invoice.number,
        "issue_date": invoice.issue_date.isoformat(),
        "due_date": invoice.due_date.isoformat() if invoice.due_date else None,
        "payment": invoice.payment,
        "notes": invoice.notes,
        "net": str(invoice.net),
        "vat": str(invoice.vat),
        "gross": str(invoice.gross),
    }


def logo_of(entity_id: UUID) -> bytes | None:
    found = _settings(entity_id)
    return bytes(found.logo) if found and found.logo else None
