"""Errors that the API reports to its caller, all in one JSON shape."""

from typing import Any

from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler


class TripError(APIException):
    """Base class. `extra` is merged into the error object."""

    status_code = 400

    def __init__(self, message: str, code: str, **extra: Any):
        super().__init__(message, code)
        self.code = code
        self.extra = extra


class PlaceError(TripError):
    """The start or the finish cannot be used."""


class NoPlanError(TripError):
    """Both places are fine, but the trip cannot be driven."""

    status_code = 422


class RoutingUnavailableError(TripError):
    """The routing server failed. Trying again later may help."""

    status_code = 502


class NoStationsError(TripError):
    """The data has not been loaded yet."""

    status_code = 503


def exception_handler(exc: Exception, context: dict[str, Any]) -> Response | None:
    response = drf_exception_handler(exc, context)
    if response is None:
        return None
    if isinstance(exc, ValidationError):
        body = {
            "code": "invalid_input",
            "message": "Check the query parameters.",
            "fields": exc.detail,
        }
    else:
        detail = response.data["detail"]
        body = {"code": detail.code, "message": detail, **getattr(exc, "extra", {})}
    response.data = {"error": body}
    return response
