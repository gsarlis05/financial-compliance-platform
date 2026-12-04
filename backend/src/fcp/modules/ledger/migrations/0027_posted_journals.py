"""Posted journals (#289): posting batches (one per send from a journal tab) and, on an entry, its
batch and the posted entry an edit corrects."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

import fcp.core.ids
from fcp.core.db.operations import composite_tenant_fk, tenant_isolation


class Migration(migrations.Migration):
    dependencies = [
        ("ledger", "0026_journal_bc_line"),
        ("tenancy", "0010_multi_currency_switch"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PostingBatch",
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
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "journal",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="ledger.journal",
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
                    "tenant",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="tenancy.tenant",
                    ),
                ),
            ],
            options={
                "db_table": "ledger_posting_batch",
                "indexes": [
                    models.Index(fields=["legal_entity", "created_at"], name="ledger_batch_by_date")
                ],
            },
        ),
        *tenant_isolation("ledger_posting_batch"),
        composite_tenant_fk("ledger_posting_batch", "legal_entity_id", "tenancy_legal_entity"),
        migrations.AddField(
            model_name="journalentry",
            name="batch",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="ledger.postingbatch",
            ),
        ),
        migrations.AddField(
            model_name="journalentry",
            name="edit_of",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="ledger.journalentry",
            ),
        ),
    ]
