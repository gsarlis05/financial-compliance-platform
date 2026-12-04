"""The journal line laid out like the owner's accounting system (#287): the other party's document
number on journal lines and journal draft lines, and Bank as a kind of account on a draft line."""

from django.db import migrations, models

KINDS = [
    ("", "None"),
    ("ACCOUNT", "Account"),
    ("CUSTOMER", "Customer"),
    ("SUPPLIER", "Supplier"),
    ("BANK", "Bank"),
]


class Migration(migrations.Migration):
    dependencies = [("ledger", "0025_journal_tabs")]

    operations = [
        migrations.AddField(
            model_name="journalline",
            name="external_document_no",
            field=models.CharField(blank=True, default="", max_length=35),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="journaldraftline",
            name="external_document_no",
            field=models.CharField(blank=True, default="", max_length=35),
            preserve_default=False,
        ),
        migrations.AlterField(
            model_name="journaldraftline",
            name="account_kind",
            field=models.CharField(blank=True, choices=KINDS, max_length=8),
        ),
        migrations.AlterField(
            model_name="journaldraftline",
            name="balancing_kind",
            field=models.CharField(blank=True, choices=KINDS, max_length=8),
        ),
    ]
