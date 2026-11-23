"""The Kobo webhook: POST /api/v1/integrations/kobo/<form_slug>/ (SPEC.md §10.1, ADR 0014).

Thin: authentication by the form's ingest token, then `services.ingest`.
"""

from __future__ import annotations

from typing import Any

from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import OpenApiParameter, OpenApiResponse, extend_schema
from rest_framework import exceptions, status
from rest_framework.parsers import JSONParser
from rest_framework.permissions import AllowAny
from rest_framework.request import Request
from rest_framework.response import Response
from rest_framework.views import APIView

from .models import SubmissionStatus
from .services import DUPLICATE, find_active_mapping, ingest, token_matches

TOKEN_HEADER = "X-Ingest-Token"  # noqa: S105 - the header name, not a secret
REJECTED_MESSAGE = "The submission was stored but rejected."


class KoboIngestView(APIView):
    """Receive one Kobo/ODK submission.

    No session or API-key authentication and no throttling: the ingest token is the
    authentication, and Kobo resends backlogs in bursts (ADR 0014).
    """

    authentication_classes: list[type] = []
    permission_classes = [AllowAny]  # the ingest token is checked in post()
    throttle_classes: list[type] = []
    parser_classes = [JSONParser]

    def get_authenticate_header(self, request: Request) -> str:
        # Makes DRF answer 401 (not 403) when the token is missing or wrong.
        return TOKEN_HEADER

    @extend_schema(
        request=OpenApiTypes.OBJECT,
        parameters=[
            OpenApiParameter(TOKEN_HEADER, OpenApiTypes.STR, OpenApiParameter.HEADER, required=True)
        ],
        responses={
            201: OpenApiResponse(OpenApiTypes.OBJECT, description="Processed"),
            200: OpenApiResponse(OpenApiTypes.OBJECT, description="Duplicate; nothing done"),
            400: OpenApiResponse(description="Body is not a JSON object; nothing stored"),
            401: OpenApiResponse(description="Missing or wrong token; nothing stored"),
            404: OpenApiResponse(description="Unknown or inactive form; nothing stored"),
            422: OpenApiResponse(description="Stored but rejected; see error details"),
        },
    )
    def post(self, request: Request, *args: Any, form_slug: str, **kwargs: Any) -> Response:
        mapping = find_active_mapping(form_slug)
        if mapping is None:
            raise exceptions.NotFound
        if not token_matches(mapping, request.headers.get(TOKEN_HEADER, "")):
            raise exceptions.AuthenticationFailed
        payload = request.data
        if not isinstance(payload, dict):
            raise exceptions.ValidationError({"payload": ["Must be a JSON object."]})

        result = ingest(mapping, payload)
        if result.status == DUPLICATE or result.submission is None:
            return Response({"status": DUPLICATE}, status=status.HTTP_200_OK)
        submission = result.submission
        if submission.status == SubmissionStatus.REJECTED:
            return Response(
                {
                    "error": {
                        "code": "validation_error",
                        "message": REJECTED_MESSAGE,
                        "details": submission.error_detail,
                    }
                },
                status=status.HTTP_422_UNPROCESSABLE_ENTITY,
            )
        return Response(
            {
                "status": submission.status,
                "submission": str(submission.pk),
                "record": {"type": submission.record_type, "id": str(submission.record_id)},
            },
            status=status.HTTP_201_CREATED,
        )
