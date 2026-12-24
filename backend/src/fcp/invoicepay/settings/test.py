"""Settings of the Invoicing & Payroll app's test suite (``backend/tests_invoicepay``)."""

from fcp.settings.test import *  # noqa: F403

from .common import *  # noqa: F403

# The shared test client reads the platform's cookie names.
SESSION_COOKIE_NAME = "__Host-fcp_session"
CSRF_COOKIE_NAME = "__Host-fcp_csrftoken"
