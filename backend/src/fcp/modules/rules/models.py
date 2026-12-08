"""The rule registry, the source library and professional verifications (M9-1, #314).

``RuleSource`` and ``RuleVersion`` are global reference data, read-only for the runtime role and
written only by the ``seed_reference_data`` command from what the owning modules register: the
rule data itself stays where it is (VAT codes in ``ledger``, box rules in ``tax``, corporate tax
and payroll rule sets in ``taxrules``). A version's content hash never changes once registered.

``ProfessionalVerification`` is tenant data and append-only: a workspace records that a
professional it engaged verified versions of a pack; the latest record per pack applies.
"""

from django.conf import settings
from django.db import models

from fcp.core.db.models import TenantOwned


class RuleSource(models.Model):
    id = models.CharField(primary_key=True, max_length=24)  # "SRC-" + 12 hex of the identity
    publisher = models.CharField(max_length=200, blank=True)
    title = models.CharField(max_length=500)
    language = models.CharField(max_length=2, blank=True)  # blank: not recorded
    url = models.CharField(max_length=1000, blank=True)
    retrieved_on = models.DateField(null=True, blank=True)  # null: never recorded (a gap)
    document_sha256 = models.CharField(max_length=64, blank=True)  # of a stored public copy
    note = models.CharField(max_length=1000, blank=True)

    class Meta:
        db_table = "rules_source"


class RuleVersion(models.Model):
    id = models.CharField(primary_key=True, max_length=120)  # "<pack>/<version>"
    pack = models.CharField(max_length=40)  # e.g. "CY.VAT.CODES"
    version = models.CharField(max_length=80)  # the owning module's id, e.g. "CY:PAY:2026"
    jurisdiction = models.CharField(max_length=2)
    effective_from = models.DateField(null=True, blank=True)  # null: no lower bound
    effective_to = models.DateField(null=True, blank=True)  # null: still in force
    content_hash = models.CharField(max_length=64)
    definition = models.JSONField()  # what the hash is of
    citations = models.JSONField(default=list)  # [{"source": id, "locator": str}]
    review_subject = models.CharField(max_length=60)
    verified = models.BooleanField(default=False)  # the row's own professional flag, if any
    registered_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "rules_version"
        constraints = [
            models.UniqueConstraint(fields=["pack", "version"], name="rules_version_unique"),
            models.CheckConstraint(
                condition=models.Q(effective_to__isnull=True)
                | models.Q(effective_from__isnull=True)
                | models.Q(effective_to__gte=models.F("effective_from")),
                name="rules_version_window_ordered",
            ),
        ]


class ProfessionalVerification(TenantOwned):
    class Outcome(models.TextChoices):
        VERIFIED = "VERIFIED"
        WITHDRAWN = "WITHDRAWN"

    pack = models.CharField(max_length=40)
    versions = models.JSONField(default=list)  # the version ids it covers
    outcome = models.CharField(max_length=9, choices=Outcome.choices)
    professional = models.CharField(max_length=200)
    qualification = models.CharField(max_length=200)  # qualification or register number
    verified_on = models.DateField()
    scope = models.CharField(max_length=2000)
    reference = models.CharField(max_length=500, blank=True)  # e.g. the engagement letter
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT,
                                    related_name="+")  # fmt: skip

    class Meta:
        db_table = "rules_professional_verification"
        indexes = [models.Index(fields=["pack", "created_at"], name="rules_verification_pack")]
        constraints = [
            models.CheckConstraint(
                condition=~models.Q(professional="")
                & ~models.Q(qualification="")
                & ~models.Q(scope=""),
                name="rules_verification_who_and_what",
            ),
        ]
