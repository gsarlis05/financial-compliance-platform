"""The app's HTTP API: the platform's routers it uses, and its own (``routes``)."""

from ninja import NinjaAPI
from ninja.security import django_auth

from fcp.core.api.handlers import install_exception_handlers
from fcp.modules.audit_log.routes import router as audit_router
from fcp.modules.banking.api import router as banking_router
from fcp.modules.identity.api import router as identity_router
from fcp.modules.invoicing.api import router as invoicing_router
from fcp.modules.ledger.api import router as ledger_router
from fcp.modules.payroll.api import router as payroll_router
from fcp.modules.registers.api import router as registers_router
from fcp.modules.rules.api import router as rules_router
from fcp.modules.taxrules.api import router as taxrules_router
from fcp.modules.tenancy.api import router as tenancy_router

from .routes import router as invoicepay_router

api = NinjaAPI(
    title="Invoicing & Payroll API",
    version="0.1.0",
    auth=django_auth,
    urls_namespace="invoicepay",
    docs_url="/docs",
)
install_exception_handlers(api)
for _router in (
    identity_router, tenancy_router, audit_router, ledger_router, registers_router,
    banking_router, payroll_router, taxrules_router, rules_router, invoicing_router,
    invoicepay_router,
):  # fmt: skip
    api.add_router("/", _router)
