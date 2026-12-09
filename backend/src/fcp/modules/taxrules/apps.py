from importlib import resources

from django.apps import AppConfig


class TaxRulesConfig(AppConfig):
    name = "fcp.modules.taxrules"
    label = "taxrules"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from fcp.core.db.reference import register_seeder  # noqa: PLC0415
        from fcp.modules.rules.api import register_cases, register_rules  # noqa: PLC0415

        from .due_dates import due_date_versions  # noqa: PLC0415
        from .models import TaxRuleSet  # noqa: PLC0415
        from .registry import corporate_tax_versions, payroll_versions  # noqa: PLC0415
        from .seed import seed_rules  # noqa: PLC0415

        register_seeder("Tax rule sets", lambda: seed_rules(TaxRuleSet))
        register_rules(
            "CORPORATE_INCOME_TAX",
            "Corporate income tax",
            "Εταιρικός φόρος εισοδήματος",
            corporate_tax_versions,
        )
        register_rules(
            "PAYROLL",
            "Payroll contributions and PAYE",
            "Εισφορές μισθοδοσίας και ΠΑΥΕ",
            payroll_versions,
        )
        register_rules(
            "DUE_DATES",
            "Tax due dates",
            "Ημερομηνίες λήξης φόρων",
            due_date_versions,
        )
        cases = resources.files(__package__).joinpath("data", "cases")
        register_cases("CORPORATE_INCOME_TAX", cases.joinpath("corporate_tax"))
        register_cases("PAYROLL", cases.joinpath("payroll"))
