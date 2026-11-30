"""Settings for version 1 on the owner's own computer (V1-3, ADR-0057).

Production-like: debug off, gunicorn, migrations by the schema-owner role only, scheduled jobs, the
documents in the local S3-compatible store and scanned by ClamAV. Served through the web container
at http://localhost:8088 without TLS. Chrome and Firefox treat ``localhost`` as a secure origin,
but Safari does not keep ``Secure`` cookies on plain http, which loses the sign-in state
("mismatching_state"). Here the cookies are therefore not ``Secure`` and drop the ``__Host-``
prefix (which requires ``Secure``); they stay HttpOnly (session) and SameSite=Lax, and everything
listens on 127.0.0.1 only, so nothing reaches them from another computer. Nothing leaves it.
"""

from .base import *  # noqa: F403
from .base import env

DEBUG = False
ALLOWED_HOSTS = [
    h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,api").split(",")
]
BANKING_PROCESS_INLINE = False  # the worker container parses imports, as when deployed
LOCAL_INSTALL = True
SESSION_COOKIE_NAME = "fcp_session"
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_NAME = "fcp_csrftoken"
CSRF_COOKIE_SECURE = False  # the documents bucket is created on install (documents_dev_bucket)
