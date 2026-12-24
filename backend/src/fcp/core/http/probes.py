"""Health probes for the load balancer and containers; no tenant data is involved."""

from django.db import DatabaseError, connection, transaction
from django.http import HttpRequest, JsonResponse


@transaction.non_atomic_requests
def healthz(_request: HttpRequest) -> JsonResponse:
    """Liveness probe. Static response; touches neither the database nor any tenant data."""
    return JsonResponse({"status": "ok"})


@transaction.non_atomic_requests
def readyz(_request: HttpRequest) -> JsonResponse:
    """Readiness probe: the database answers. Reads no table, so no tenant data is involved."""
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
    except DatabaseError:
        return JsonResponse({"status": "unavailable", "database": "unreachable"}, status=503)
    return JsonResponse({"status": "ok", "database": "ok"})
