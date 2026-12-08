from django.apps import AppConfig


class ProjectionsConfig(AppConfig):
    name = "fcp.modules.projections"
    label = "projections"
    default_auto_field = "django.db.models.BigAutoField"

    def ready(self) -> None:
        from fcp.modules.rules.api import register_case_runner  # noqa: PLC0415

        from . import runs  # noqa: F401, PLC0415 (registers the PROJECTION engine)
        from .cases import run  # noqa: PLC0415

        register_case_runner("CORPORATE_INCOME_TAX", run)
