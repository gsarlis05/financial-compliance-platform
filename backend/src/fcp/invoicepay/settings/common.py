"""What makes Invoicing & Payroll a separate app; imported last by each of its settings files.

Only the modules it uses are installed, so its database holds only their tables.
"""

from fcp.settings.base import DATABASES, env

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "fcp.core.db",
    "fcp.modules.identity",
    "fcp.modules.tenancy",
    "fcp.modules.audit_log",
    "fcp.modules.ledger",
    "fcp.modules.registers",
    "fcp.modules.banking",
    "fcp.modules.payroll",
    "fcp.modules.taxrules",
    "fcp.modules.invoicing",
    "fcp.modules.rules",
]
ROOT_URLCONF = "fcp.invoicepay.urls"
WSGI_APPLICATION = "fcp.invoicepay.wsgi.application"

# Its own database, next to the platform's.
DATABASES["default"]["NAME"] = env("INVOICEPAY_DB", "fcp_invoicepay")

# Browsers share cookies between ports of one host: different names keep the platform and this app
# from signing each other out when both run on one computer.
SESSION_COOKIE_NAME = "__Host-invoicepay_session"
CSRF_COOKIE_NAME = "__Host-invoicepay_csrftoken"

DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "Invoicing & Payroll <payroll@localhost>")
