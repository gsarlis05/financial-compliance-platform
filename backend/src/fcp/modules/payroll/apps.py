from django.apps import AppConfig


class PayrollConfig(AppConfig):
    name = "fcp.modules.payroll"
    label = "payroll"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from fcp.modules.registers.api import register_due_source  # noqa: PLC0415
        from fcp.modules.rules.api import (  # noqa: PLC0415
            register_case_runner,
            register_revision_check,
        )

        from . import revisions  # noqa: PLC0415
        from .calendar import items  # noqa: PLC0415
        from .cases import run  # noqa: PLC0415

        register_case_runner("PAYROLL", run)
        register_revision_check(revisions.check)
        register_due_source("payroll", items)
