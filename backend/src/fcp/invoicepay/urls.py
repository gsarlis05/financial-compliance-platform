"""Root URLs of the Invoicing & Payroll app: the platform's sign-in and probes, its own API."""

from django.urls import path

from fcp.core.http.probes import healthz, readyz
from fcp.modules.identity import views as auth_views

from .http import api

handler404 = "fcp.core.http.problem.handler404"
handler500 = "fcp.core.http.problem.handler500"

urlpatterns = [
    path("healthz", healthz, name="healthz"),
    path("readyz", readyz, name="readyz"),
    path("auth/login", auth_views.login_view, name="login"),
    path("auth/callback", auth_views.callback_view, name="oidc-callback"),
    path("auth/logout", auth_views.logout_view, name="logout"),
    path("api/", api.urls),
]
