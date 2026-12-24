"""WSGI entry point of the Invoicing & Payroll app."""

import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "fcp.invoicepay.settings.dev")
application = get_wsgi_application()
