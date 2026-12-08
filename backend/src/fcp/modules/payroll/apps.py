from django.apps import AppConfig


class PayrollConfig(AppConfig):
    name = "fcp.modules.payroll"
    label = "payroll"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from fcp.modules.rules.api import register_case_runner  # noqa: PLC0415

        from .cases import run  # noqa: PLC0415

        register_case_runner("PAYROLL", run)
