from django.apps import AppConfig


class TaxConfig(AppConfig):
    name = "fcp.modules.tax"
    label = "tax"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from fcp.modules.rules.api import register_rules  # noqa: PLC0415

        from .boxes import registry_versions  # noqa: PLC0415

        register_rules("VAT_BOXES", "VAT return box rules", "Κανόνες θυρίδων δήλωσης ΦΠΑ",
                       registry_versions)  # fmt: skip
