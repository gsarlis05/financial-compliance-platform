"""Sales invoices (#267).

An invoice is a draft until it is approved. Approval gives it the next number of an unbroken
yearly sequence and posts its entry; from then on it never changes. A mistake is corrected by a
credit note, which reverses the entry. Every table is tenant-owned with FORCE row-level security
and composite keys that keep rows inside one legal entity (migration 0001).
"""

from django.conf import settings
from django.db import models

from fcp.core.db.models import TenantOwned

LEGAL_ENTITY = "tenancy.LegalEntity"


class InvoiceSettings(TenantOwned):
    """What the invoice PDF shows about the company, set once per legal entity."""

    legal_entity = models.OneToOneField(LEGAL_ENTITY, on_delete=models.PROTECT, related_name="+")
    address = models.CharField(max_length=500, blank=True)
    vat_no = models.CharField(max_length=30, blank=True)
    phone = models.CharField(max_length=40, blank=True)
    email = models.CharField(max_length=320, blank=True)
    bank_name = models.CharField(max_length=120, blank=True)
    iban = models.CharField(max_length=40, blank=True)
    bic = models.CharField(max_length=11, blank=True)
    footer = models.CharField(max_length=500, blank=True)
    logo = models.BinaryField(null=True, blank=True)
    logo_type = models.CharField(max_length=20, blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                   related_name="+")  # fmt: skip
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "invoicing_settings"


class Invoice(TenantOwned):
    class Status(models.TextChoices):
        DRAFT = "DRAFT"
        SUBMITTED = "SUBMITTED"
        ISSUED = "ISSUED"
        CREDITED = "CREDITED"

    class Payment(models.TextChoices):
        CREDIT = "CREDIT"  # on credit: the customer owes it (receivables)
        CASH = "CASH"  # paid at once into the bank or cash account chosen

    legal_entity = models.ForeignKey(LEGAL_ENTITY, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT)
    number = models.CharField(max_length=20, blank=True)
    issue_date = models.DateField()
    due_date = models.DateField(null=True, blank=True)
    customer_id = models.UUIDField()
    customer_address = models.CharField(max_length=500, blank=True)
    payment = models.CharField(max_length=6, choices=Payment.choices, default=Payment.CREDIT)
    cash_account_id = models.UUIDField(null=True, blank=True)
    notes = models.CharField(max_length=1000, blank=True)
    # Fixed at approval: what the PDF shows forever after.
    snapshot = models.JSONField(default=dict, blank=True)
    net = models.DecimalField(max_digits=19, decimal_places=2, default=0)
    vat = models.DecimalField(max_digits=19, decimal_places=2, default=0)
    gross = models.DecimalField(max_digits=19, decimal_places=2, default=0)
    entry_id = models.UUIDField(null=True, blank=True)
    prepared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                    related_name="+")  # fmt: skip
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                    related_name="+", null=True, blank=True)  # fmt: skip
    approved_at = models.DateTimeField(null=True, blank=True)
    self_approved = models.BooleanField(default=False)
    rejection_reason = models.CharField(max_length=500, blank=True)
    credit_note_number = models.CharField(max_length=20, blank=True)
    credit_reason = models.CharField(max_length=500, blank=True)
    credited_at = models.DateTimeField(null=True, blank=True)
    credit_entry_id = models.UUIDField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "invoicing_invoice"
        constraints = [
            models.UniqueConstraint(
                fields=["legal_entity", "number"], condition=~models.Q(number=""),
                name="invoicing_invoice_number_once",
            ),
        ]  # fmt: skip


class InvoiceLine(TenantOwned):
    legal_entity = models.ForeignKey(LEGAL_ENTITY, on_delete=models.PROTECT, related_name="+")
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="lines")
    position = models.PositiveSmallIntegerField()
    description = models.CharField(max_length=300)
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price = models.DecimalField(max_digits=19, decimal_places=2)
    vat_code_id = models.CharField(max_length=40)
    revenue_account_id = models.UUIDField()
    net = models.DecimalField(max_digits=19, decimal_places=2)
    vat = models.DecimalField(max_digits=19, decimal_places=2)

    class Meta:
        db_table = "invoicing_line"
        ordering = ["position"]


class NumberCounter(TenantOwned):
    """The last number given per legal entity, kind and year: an unbroken sequence."""

    legal_entity = models.ForeignKey(LEGAL_ENTITY, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=3)  # INV or CN
    year = models.PositiveSmallIntegerField()
    last = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "invoicing_counter"
        constraints = [
            models.UniqueConstraint(fields=["legal_entity", "kind", "year"],
                                    name="invoicing_counter_once"),
        ]  # fmt: skip
