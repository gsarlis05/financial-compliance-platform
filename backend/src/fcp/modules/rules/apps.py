from typing import Any

from django.apps import AppConfig
from django.db import connections
from django.db.models.signals import post_migrate


def _sync_after_migrate(**kwargs: Any) -> None:
    """Rule data is seeded by migrations, so the registry follows every ``migrate`` (M9-1)."""
    from .registry import sync  # noqa: PLC0415

    with connections[kwargs.get("using", "default")].cursor() as cursor:
        cursor.execute("SELECT to_regclass('rules_version') IS NOT NULL")
        row = cursor.fetchone()
    if row and row[0]:  # not while the rules migrations are unapplied
        sync()


class RulesConfig(AppConfig):
    name = "fcp.modules.rules"
    label = "rules"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from fcp.core.db.reference import register_seeder  # noqa: PLC0415

        from .registry import sync  # noqa: PLC0415

        # After the VAT codes, tax and payroll rule sets: it reads what they seed.
        register_seeder("Rule registry", sync, last=True)
        # A module-level receiver: Django holds receivers by weak reference.
        post_migrate.connect(_sync_after_migrate, sender=self, dispatch_uid="fcp.rules.sync")
