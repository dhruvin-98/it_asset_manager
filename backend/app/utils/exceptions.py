"""Define reusable application exceptions with safe public messages."""


class AppBaseException(Exception):
    """Base exception carrying a public message and error metadata."""

    status_code = 500
    error_code = "INTERNAL_ERROR"
    default_message = "An unexpected error occurred."

    def __init__(self, message: str | None = None) -> None:
        self.message = self.default_message if message is None else message
        super().__init__(self.message)


class NotFoundError(AppBaseException):
    """Raised when a requested resource cannot be found."""

    status_code = 404
    error_code = "NOT_FOUND"
    default_message = "The requested resource was not found."


class ValidationError(AppBaseException):
    """Raised when input violates application validation rules."""

    status_code = 422
    error_code = "VALIDATION_ERROR"
    default_message = "The supplied data is invalid."


class UnauthorizedError(AppBaseException):
    """Raised when valid authentication is required."""

    status_code = 401
    error_code = "UNAUTHORIZED"
    default_message = "Authentication is required."


class ForbiddenError(AppBaseException):
    """Raised when a user lacks permission for an operation."""

    status_code = 403
    error_code = "FORBIDDEN"
    default_message = "You do not have permission for this action."


class ConflictError(AppBaseException):
    """Raised when an operation conflicts with existing application state."""

    status_code = 409
    error_code = "CONFLICT"
    default_message = "The request conflicts with existing data."


class DatabaseUnavailableError(AppBaseException):
    """Raised when the database is temporarily unavailable."""

    status_code = 503
    error_code = "DATABASE_UNAVAILABLE"
    default_message = "The database is temporarily unavailable."
