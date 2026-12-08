from importlib import resources

from django.apps import AppConfig


class LedgerConfig(AppConfig):
    name = "fcp.modules.ledger"
    label = "ledger"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from fcp.core.db.reference import register_seeder  # noqa: PLC0415
        from fcp.modules.rules.api import (  # noqa: PLC0415
            register_case_runner,
            register_cases,
            register_rules,
        )

        from . import vat  # noqa: PLC0415
        from .models import VatCode  # noqa: PLC0415
        from .vat import registry_versions, run_case, seed_catalogue  # noqa: PLC0415

        register_seeder("VAT code catalogue", lambda: seed_catalogue(VatCode))
        register_rules("VAT_CODES", "VAT codes", "Κωδικοί ΦΠΑ", registry_versions)
        register_cases("VAT_CODES", resources.files(vat).joinpath("cases"))
        register_case_runner("VAT_CODES", run_case)
