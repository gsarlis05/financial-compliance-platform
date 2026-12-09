from django.apps import AppConfig


class ProjectionsConfig(AppConfig):
    name = "fcp.modules.projections"
    label = "projections"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from fcp.modules.registers.api import register_due_source  # noqa: PLC0415
        from fcp.modules.rules.api import register_case_runner  # noqa: PLC0415

        from . import runs  # noqa: F401, PLC0415 (registers the PROJECTION engine)
        from .calendar import items  # noqa: PLC0415
        from .cases import run  # noqa: PLC0415

        register_case_runner("CORPORATE_INCOME_TAX", run)
        register_due_source("corporate_tax", items)
