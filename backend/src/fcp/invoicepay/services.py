"""What this app adds to the platform's modules.

- **Set up a company** in one step: the workspace, the chart of accounts, this year and the next,
  the bank account and the details printed on invoices. The app is for one person per company, so
  that person's approvals are recorded as self-approved (ADR-0055).
- **Record a customer's payment** of an issued invoice, in full or in part: Dr the bank account,
  Cr the customer's receivable, matched to the invoice once posted.
- **Finish an entry** (a pay run, a salary payment): send, approve and post it as far as the
  person may.

Every amount is posted by the ledger and every match checked by the register.
"""

from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal, InvalidOperation
from uuid import UUID

from django.db import transaction
from django.utils import timezone

from fcp.core.errors import NotFoundError, ValidationFailedError
from fcp.modules.banking.api import active_bank_account, add_bank_account, valid_iban
from fcp.modules.identity.api import User
from fcp.modules.invoicing.api import Invoice, SettingsInput, invoice_list, save_invoice_settings
from fcp.modules.ledger.api import (
    EntryInput,
    JournalEntry,
    JournalLine,
    LineInput,
    account_list,
    add_fiscal_year,
    apply_account_template,
    create_entry_draft,
    finish_entry,
)
from fcp.modules.registers.api import OpenItem, allocate, open_items
from fcp.modules.tenancy.api import (
    LegalEntity,
    WorkspaceContext,
    get_entity,
    open_workspace,
    set_one_person_enabled,
)

ZERO = Decimal("0.00")
TEMPLATE, BANK_ACCOUNT = "cy_business", "1300"
RECEIVABLE = "RECEIVABLE"
WAITING = (
    JournalEntry.Status.DRAFT,
    JournalEntry.Status.SUBMITTED,
    JournalEntry.Status.APPROVED,
)


def _invalid(name: str, message: str) -> ValidationFailedError:
    return ValidationFailedError(message, field_errors={name: [message]})


# --- set up a company ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CompanyInput:
    name: str
    registration_no: str = ""
    vat_no: str = ""
    address: str = ""
    email: str = ""
    phone: str = ""
    bank_name: str = ""
    iban: str = ""


@transaction.atomic
def set_up_company(user: User, data: CompanyInput) -> tuple[WorkspaceContext, UUID]:
    """Everything a new company needs before its first invoice or pay run, or nothing at all."""
    name = data.name.strip()
    if not name:
        raise _invalid("name", "Give the company's legal name.")
    iban = valid_iban(data.iban)
    ctx = open_workspace(user, name=name, kind="BUSINESS", entity_name=name,
                         registration_no=data.registration_no.strip())  # fmt: skip
    entity = LegalEntity.objects.get(tenant=ctx.tenant)
    accounts = {a.code: a for a in apply_account_template(ctx, entity.id, TEMPLATE)}
    year = timezone.localdate().year
    for start in (year, year + 1):
        add_fiscal_year(ctx, entity.id, start_date=date(start, 1, 1))
    add_bank_account(ctx, entity.id, ledger_account_id=accounts[BANK_ACCOUNT].id,
                     name=data.bank_name.strip() or "Current account", iban=iban)  # fmt: skip
    save_invoice_settings(ctx, entity.id, SettingsInput(
        address=data.address, vat_no=data.vat_no, phone=data.phone, email=data.email,
        bank_name=data.bank_name, iban=iban,
    ))  # fmt: skip
    set_one_person_enabled(ctx, True)
    return ctx, entity.id


# --- customers' payments --------------------------------------------------------------------------


@dataclass(frozen=True)
class Balance:
    """What a customer still owes on an issued invoice on credit."""

    invoice: Invoice
    open_amount: Decimal
    pending: Decimal  # payments recorded and waiting for approval

    @property
    def paid(self) -> Decimal:
        return self.invoice.gross - self.open_amount


def _items(ctx: WorkspaceContext, entity_id: UUID) -> list[OpenItem]:
    return open_items(ctx, entity_id, as_of=date.max, side=RECEIVABLE, include_settled=True)


def _pending(entity_id: UUID) -> dict[tuple[UUID | None, str], Decimal]:
    """Payments not posted yet, by customer and invoice number."""
    found: dict[tuple[UUID | None, str], Decimal] = defaultdict(lambda: ZERO)
    for line in JournalLine.objects.filter(
        entry__legal_entity_id=entity_id, entry__status__in=WAITING,
        account__control_type=RECEIVABLE, credit__gt=0,
    ).exclude(reference=""):  # fmt: skip
        found[(line.counterparty_id, line.reference)] += line.credit
    return found


def balances(ctx: WorkspaceContext, entity_id: UUID) -> list[Balance]:
    owed = {i.entry_id: i.open_amount for i in _items(ctx, entity_id) if i.kind == "INVOICE"}
    pending = _pending(entity_id)
    return [
        Balance(inv, owed[inv.entry_id], pending.get((inv.customer_id, inv.number), ZERO))
        for inv in invoice_list(ctx, entity_id, Invoice.Status.ISSUED)
        if inv.payment == Invoice.Payment.CREDIT and inv.entry_id in owed
    ]


def _amount(raw: str) -> Decimal:
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise _invalid("amount", "Give the amount received.") from None
    if not value.is_finite() or value <= 0 or value != value.quantize(ZERO):
        raise _invalid("amount", "The amount is more than zero, in whole cents.")
    return value


@transaction.atomic
def record_payment(
    ctx: WorkspaceContext, entity_id: UUID, invoice_id: UUID, *, bank_account_id: UUID,
    paid_on: date, amount: str,
) -> JournalEntry:  # fmt: skip
    """A customer's payment of one invoice; posted and matched at once when the person may."""
    entity = get_entity(ctx, entity_id, "ledger.entry.create")
    value = _amount(amount)
    # Payments of one entity are recorded one at a time, so two cannot both take the balance.
    LegalEntity.objects.select_for_update().get(id=entity.id)
    due = next((b for b in balances(ctx, entity.id) if b.invoice.id == invoice_id), None)
    if due is None:
        raise NotFoundError("No issued invoice on credit was found to pay.")
    if paid_on < due.invoice.issue_date:
        raise _invalid("paid_on", "The payment cannot be dated before the invoice.")
    if paid_on > timezone.localdate():
        raise _invalid("paid_on", "The payment cannot be dated in the future.")
    left = due.open_amount - due.pending
    if value > left:
        raise _invalid("amount", f"Only {left:.2f} is still owed on {due.invoice.number}.")
    bank = active_bank_account(ctx, entity.id, bank_account_id)
    control = next(a for a in account_list(ctx, entity.id) if a.control_type == RECEIVABLE)
    text = f"Payment of invoice {due.invoice.number}"
    entry = create_entry_draft(ctx, entity.id, EntryInput(
        accounting_date=paid_on,
        description=f"{text} · {due.invoice.snapshot['customer']['name']}"[:200],
        lines=[
            LineInput(bank.ledger_account_id, debit=f"{value:.2f}", memo=text,
                      reference=due.invoice.number),
            LineInput(control.id, credit=f"{value:.2f}", memo=text,
                      counterparty_id=due.invoice.customer_id, reference=due.invoice.number),
        ],
    ))  # fmt: skip
    return finish(ctx, entity.id, entry.id)


def _match(ctx: WorkspaceContext, entity_id: UUID, entry: JournalEntry) -> None:
    """Match a posted customer payment to the issued invoice whose number it carries."""
    items = _items(ctx, entity_id)
    issued = {
        (inv.customer_id, inv.number): inv.entry_id
        for inv in invoice_list(ctx, entity_id, Invoice.Status.ISSUED)
    }
    for paid in items:
        if paid.entry_id != entry.id or paid.kind != "PAYMENT":
            continue
        entry_id = issued.get((paid.counterparty_id, paid.reference))
        owed = next((i for i in items if i.entry_id == entry_id and i.kind == "INVOICE"), None)
        if owed is None:
            continue
        amount = min(paid.open_amount, owed.open_amount)
        if amount > 0:
            allocate(ctx, entity_id, invoice_line_id=owed.line_id, payment_line_id=paid.line_id,
                     amount=amount)  # fmt: skip


@transaction.atomic
def finish(ctx: WorkspaceContext, entity_id: UUID, entry_id: UUID) -> JournalEntry:
    entry = finish_entry(ctx, entity_id, entry_id)
    if entry.status == JournalEntry.Status.POSTED and ctx.can(
        "registers.allocation.manage", entity_id
    ):
        _match(ctx, entity_id, entry)
    return entry
