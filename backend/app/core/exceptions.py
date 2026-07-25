"""Generic application exception hierarchy.

These are deliberately entity-agnostic -- Phase 2/3 services and repositories
will raise these (e.g. `raise NotFoundException("Material not found")`)
rather than defining a new exception class per entity.
"""


class AppException(Exception):
    """Base class for all application-raised (as opposed to unexpected) errors."""

    status_code: int = 500

    def __init__(self, message: str) -> None:
        self.message = message
        super().__init__(message)


class NotFoundException(AppException):
    """Raised when a requested resource does not exist."""

    status_code = 404


class ValidationException(AppException):
    """Raised when input fails a business-rule validation the schema layer can't express."""

    status_code = 422


class ConflictException(AppException):
    """Raised when an operation would violate a uniqueness or state constraint."""

    status_code = 409
