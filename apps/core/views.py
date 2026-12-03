"""Operational endpoints."""

import logging

from django.conf import settings
from django.db import DatabaseError, connection
from django.http import HttpRequest, HttpResponsePermanentRedirect, JsonResponse
from django.templatetags.static import static
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_safe

logger = logging.getLogger(__name__)


@never_cache
@require_safe
def healthz(request: HttpRequest) -> JsonResponse:
    """Liveness and database check for load balancers and deploy smoke tests.

    No authentication and no data (SPEC.md §13). Returns 503 if the database
    cannot run a trivial query, so a broken deploy fails its smoke test.
    """
    try:
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1")
            cursor.fetchone()
        db_status = "ok"
    except DatabaseError:
        logger.exception("Health check: database query failed")
        db_status = "error"

    healthy = db_status == "ok"
    return JsonResponse(
        {"status": "ok" if healthy else "error", "db": db_status, "version": settings.APP_VERSION},
        status=200 if healthy else 503,
    )


@require_safe
def favicon(request: HttpRequest) -> HttpResponsePermanentRedirect:
    """Send /favicon.ico to the static icon: browsers and link crawlers ask for it at the root."""
    return HttpResponsePermanentRedirect(static("img/favicon.ico"))
