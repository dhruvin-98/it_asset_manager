"""Application exceptions and their sanitized HTTP responses."""

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse


class ApplicationError(Exception):
    """Base class for errors with a fixed, client-safe HTTP response."""

    status_code = status.HTTP_500_INTERNAL_SERVER_ERROR
    public_detail = "Internal server error."


class InvalidAssetError(ApplicationError):
    """The asset data is invalid."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    public_detail = "Invalid asset."


class InvalidTicketError(ApplicationError):
    """The ticket data is invalid."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    public_detail = "Invalid ticket."


class InvalidStatusTransitionError(ApplicationError):
    """The requested status transition conflicts with the current status."""

    status_code = status.HTTP_409_CONFLICT
    public_detail = "Invalid status transition."


class SLAConfigurationError(ApplicationError):
    """The SLA configuration cannot be used."""


class FileProcessingError(ApplicationError):
    """The supplied file could not be processed."""

    status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    public_detail = "File processing failed."


class DatabaseConnectionError(ApplicationError):
    """The database is unavailable."""

    status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    public_detail = "Database unavailable."


def register_exception_handlers(app: FastAPI) -> None:
    """Install consistent HTTP handlers for application and unexpected errors."""
    app.add_exception_handler(ApplicationError, handle_application_error)
    app.add_exception_handler(Exception, handle_unexpected_error)


async def handle_application_error(
    _request: Request, exc: ApplicationError
) -> JSONResponse:
    """Return fixed error details without serializing the underlying exception."""
    return JSONResponse(
        status_code=exc.status_code,
        content={"detail": exc.public_detail},
    )


async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
    """Return a generic 500 while the ASGI server logs the exception."""
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={"detail": "Internal server error."},
    )
