"""Judgment records (M9-4, #317; ADR-0089), enforced by the database.

- A judgment starts as proposed. Its content (entity, number, question, decision, rationale,
  sources, evidence, the lines it covers, what it decides, what it supersedes, its preparer) never
  changes.
- It is decided once: approved or rejected. The approver is not the preparer, unless it is marked
  self-approved in a one-person workspace (``tenancy_self_approval_guard``).
- A new judgment may supersede only an approved judgment of the same entity. An approved judgment
  changes only to become superseded, once the judgment that supersedes it is approved.
- Nothing is deleted.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import fcp.core.ids
from fcp.core.db.operations import composite_tenant_fk, tenant_isolation

GUARD = r"""
CREATE OR REPLACE FUNCTION tax_vat_judgment_guard() RETURNS trigger LANGUAGE plpgsql AS
$$
DECLARE
    prior tax_vat_judgment%ROWTYPE;
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'judgments are kept' USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF TG_OP = 'INSERT' THEN
        IF NEW.status <> 'PROPOSED' OR NEW.decided_by_id IS NOT NULL OR NEW.self_approved
           OR NEW.superseded_at IS NOT NULL THEN
            RAISE EXCEPTION 'a judgment starts as proposed'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        IF NEW.supersedes_id IS NOT NULL THEN
            SELECT * INTO prior FROM tax_vat_judgment WHERE id = NEW.supersedes_id;
            IF prior.status IS DISTINCT FROM 'APPROVED'
               OR prior.legal_entity_id <> NEW.legal_entity_id THEN
                RAISE EXCEPTION 'a judgment supersedes an approved judgment of the same entity'
                    USING ERRCODE = 'integrity_constraint_violation';
            END IF;
        END IF;
        RETURN NEW;
    END IF;
    IF (NEW.id, NEW.tenant_id, NEW.created_at, NEW.legal_entity_id, NEW.number, NEW.question,
        NEW.decision, NEW.rationale, NEW.sources, NEW.evidence, NEW.uncertain, NEW.category,
        NEW.line_kind, NEW.applies_from, NEW.applies_to, NEW.entries, NEW.outcome, NEW.boxes,
        NEW.supersedes_id, NEW.created_by_id)
       IS DISTINCT FROM
       (OLD.id, OLD.tenant_id, OLD.created_at, OLD.legal_entity_id, OLD.number, OLD.question,
        OLD.decision, OLD.rationale, OLD.sources, OLD.evidence, OLD.uncertain, OLD.category,
        OLD.line_kind, OLD.applies_from, OLD.applies_to, OLD.entries, OLD.outcome, OLD.boxes,
        OLD.supersedes_id, OLD.created_by_id) THEN
        RAISE EXCEPTION 'the content of a judgment never changes; prepare a new one'
            USING ERRCODE = 'integrity_constraint_violation';
    END IF;
    IF OLD.status = 'PROPOSED' AND NEW.status IN ('APPROVED', 'REJECTED')
       AND NEW.superseded_at IS NULL THEN
        IF NEW.status = 'APPROVED' AND NEW.decided_by_id = NEW.created_by_id
           AND NOT (NEW.self_approved AND tenancy_one_person(NEW.tenant_id)) THEN
            RAISE EXCEPTION 'the person who prepared a judgment cannot approve it'
                USING ERRCODE = 'integrity_constraint_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.status = 'APPROVED' AND NEW.status = 'SUPERSEDED' AND NEW.superseded_at IS NOT NULL
       AND (NEW.decided_by_id, NEW.decided_at, NEW.decision_note, NEW.self_approved)
           IS NOT DISTINCT FROM
           (OLD.decided_by_id, OLD.decided_at, OLD.decision_note, OLD.self_approved)
       AND EXISTS (SELECT 1 FROM tax_vat_judgment j
                    WHERE j.supersedes_id = OLD.id AND j.status = 'APPROVED') THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'an approved judgment never changes (% to %)', OLD.status, NEW.status
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$;
CREATE TRIGGER tax_vat_judgment_guard BEFORE INSERT OR UPDATE OR DELETE ON tax_vat_judgment
    FOR EACH ROW EXECUTE FUNCTION tax_vat_judgment_guard();
CREATE TRIGGER tax_vat_judgment_self_approval
    BEFORE INSERT OR UPDATE OF self_approved ON tax_vat_judgment
    FOR EACH ROW EXECUTE FUNCTION tenancy_self_approval_guard();
"""

REVERSE = """
DROP TRIGGER IF EXISTS tax_vat_judgment_self_approval ON tax_vat_judgment;
DROP TRIGGER IF EXISTS tax_vat_judgment_guard ON tax_vat_judgment;
DROP FUNCTION IF EXISTS tax_vat_judgment_guard();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("tax", "0008_vies_guard"),
        ("tenancy", "0010_multi_currency_switch"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="VatJudgment",
            fields=[
                (
                    "id",
                    models.UUIDField(
                        default=fcp.core.ids.uuid7,
                        editable=False,
                        primary_key=True,
                        serialize=False,
                    ),
                ),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                ("number", models.PositiveIntegerField()),
                ("question", models.CharField(max_length=500)),
                ("decision", models.CharField(max_length=500)),
                ("rationale", models.TextField(max_length=4000)),
                ("sources", models.JSONField()),
                ("evidence", models.CharField(blank=True, max_length=500)),
                ("uncertain", models.BooleanField(default=False)),
                ("category", models.CharField(max_length=40)),
                ("line_kind", models.CharField(max_length=12)),
                ("applies_from", models.DateField()),
                ("applies_to", models.DateField(blank=True, null=True)),
                ("entries", models.JSONField(blank=True, default=list)),
                (
                    "outcome",
                    models.CharField(
                        choices=[("MAPPED", "Mapped"), ("EXCLUDED", "Excluded")],
                        max_length=8,
                    ),
                ),
                ("boxes", models.JSONField(blank=True, default=list)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("PROPOSED", "Proposed"),
                            ("APPROVED", "Approved"),
                            ("REJECTED", "Rejected"),
                            ("SUPERSEDED", "Superseded"),
                        ],
                        default="PROPOSED",
                        max_length=10,
                    ),
                ),
                ("decided_at", models.DateTimeField(blank=True, null=True)),
                ("decision_note", models.CharField(blank=True, max_length=500)),
                ("self_approved", models.BooleanField(default=False)),
                ("superseded_at", models.DateTimeField(blank=True, null=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "decided_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "legal_entity",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="tenancy.legalentity",
                    ),
                ),
                (
                    "supersedes",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="tax.vatjudgment",
                    ),
                ),
                (
                    "tenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="tenancy.tenant",
                    ),
                ),
            ],
            options={
                "db_table": "tax_vat_judgment",
                "constraints": [
                    models.UniqueConstraint(
                        fields=("legal_entity", "number"),
                        name="tax_vat_judgment_number",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(("question", ""), _negated=True),
                            models.Q(("decision", ""), _negated=True),
                            models.Q(("rationale", ""), _negated=True),
                        ),
                        name="tax_vat_judgment_reasoned",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            (
                                "line_kind__in",
                                ("OUTPUT_VAT", "INPUT_VAT", "NET_SALE", "NET_PURCHASE"),
                            )
                        ),
                        name="tax_vat_judgment_line",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("applies_to__isnull", True),
                            ("applies_to__gte", models.F("applies_from")),
                            _connector="OR",
                        ),
                        name="tax_vat_judgment_window",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("status", "PROPOSED"),
                            models.Q(
                                ("decided_at__isnull", False),
                                ("decided_by__isnull", False),
                            ),
                            _connector="OR",
                        ),
                        name="tax_vat_judgment_decided",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(
                                ("status__in", ("APPROVED", "SUPERSEDED")),
                                _negated=True,
                            ),
                            models.Q(("decided_by", models.F("created_by")), _negated=True),
                            ("self_approved", True),
                            _connector="OR",
                        ),
                        name="tax_vat_judgment_sod",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("self_approved", False),
                            models.Q(
                                ("decided_by", models.F("created_by")),
                                ("status__in", ("APPROVED", "SUPERSEDED")),
                            ),
                            _connector="OR",
                        ),
                        name="tax_vat_judgment_self_approved",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(
                                ("status__in", ("PROPOSED", "APPROVED", "REJECTED")),
                                ("superseded_at__isnull", True),
                            ),
                            models.Q(
                                ("status", "SUPERSEDED"),
                                ("superseded_at__isnull", False),
                            ),
                            _connector="OR",
                        ),
                        name="tax_vat_judgment_superseded",
                    ),
                ],
            },
        ),
        *tenant_isolation("tax_vat_judgment"),
        composite_tenant_fk("tax_vat_judgment", "legal_entity_id", "tenancy_legal_entity"),
        composite_tenant_fk("tax_vat_judgment", "supersedes_id", "tax_vat_judgment"),
        migrations.RunSQL(GUARD, REVERSE),
    ]
