"""Journal tabs (#275): each draft line of the general journal belongs to a journal (tab)."""

from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [("ledger", "0024_journal_draft_lines")]

    operations = [
        migrations.AddField(
            model_name="journaldraftline",
            name="journal_code",
            field=models.CharField(default="GJ", max_length=10),
        ),
        migrations.RemoveIndex(model_name="journaldraftline", name="ledger_jdl_order"),
        migrations.AddIndex(
            model_name="journaldraftline",
            index=models.Index(
                fields=["legal_entity", "user", "journal_code", "position"],
                name="ledger_jdl_journal_order",
            ),
        ),
    ]
