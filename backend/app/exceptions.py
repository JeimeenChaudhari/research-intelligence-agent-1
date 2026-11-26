"""Custom exception hierarchy for the Research Intelligence Agent."""


class AppError(Exception):
    """Base application error that maps cleanly to an RFC 7807 response."""

    def __init__(
        self,
        message: str,
        *,
        status_code: int = 500,
        title: str = "Application Error",
        error_type: str = "about:blank",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.title = title
        self.error_type = error_type


class ConfigurationError(AppError):
    """Raised when required configuration is missing or invalid."""

    def __init__(self, message: str) -> None:
        super().__init__(
            message,
            status_code=500,
            title="Configuration Error",
        )


class NotFoundError(AppError):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str = "Resource not found.") -> None:
        super().__init__(
            message,
            status_code=404,
            title="Not Found",
        )


class ConflictError(AppError):
    """Raised when a request conflicts with current resource state."""

    def __init__(self, message: str = "Resource state conflict.") -> None:
        super().__init__(
            message,
            status_code=409,
            title="Conflict",
        )
