"""Local development of the Invoicing & Payroll app (``make invoicepay-backend``)."""

from fcp.settings.dev import *  # noqa: F403

from .common import *  # noqa: F403

OIDC_REDIRECT_URI = "http://localhost:5174/auth/callback"
OIDC_POST_LOGOUT_REDIRECT_URI = "http://localhost:5174/"
CSRF_TRUSTED_ORIGINS = ["http://localhost:5174"]
APP_URL = "http://localhost:5174"
