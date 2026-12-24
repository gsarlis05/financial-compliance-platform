"""The Invoicing & Payroll app on the owner's own computer (deploy/invoicepay/compose.yaml).

As ``fcp.settings.local``: production-like, plain http on 127.0.0.1 only, so the cookies are not
``Secure`` (Safari drops such cookies on http://localhost).
"""

from fcp.settings.local import *  # noqa: F403

from .common import *  # noqa: F403

SESSION_COOKIE_NAME = "invoicepay_session"
CSRF_COOKIE_NAME = "invoicepay_csrftoken"
