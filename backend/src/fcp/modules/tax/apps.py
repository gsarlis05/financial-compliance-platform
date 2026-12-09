from django.apps import AppConfig


class TaxConfig(AppConfig):
    name = "fcp.modules.tax"
    label = "tax"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from fcp.modules.registers.api import register_due_source  # noqa: PLC0415
        from fcp.modules.rules.api import (  # noqa: PLC0415
            register_case_runner,
            register_cases,
            register_revision_check,
            register_rules,
        )

        from . import revisions  # noqa: PLC0415
        from .boxes import DATA, registry_versions  # noqa: PLC0415
        from .calendar import items  # noqa: PLC0415
        from .cases import run  # noqa: PLC0415

        register_rules("VAT_BOXES", "VAT return box rules", "Κανόνες θυρίδων δήλωσης ΦΠΑ",
                       registry_versions)  # fmt: skip
        register_cases("VAT_BOXES", DATA / "cases")
        register_case_runner("VAT_BOXES", run)
        register_revision_check(revisions.check)
        register_due_source("vat", items)
