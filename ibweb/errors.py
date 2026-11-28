"""Exceptions raised by ibweb."""
from __future__ import annotations


class IBWebError(Exception):
    """Base class for every ibweb error."""

    def __init__(self, message: str = "") -> None:
        self.message = message
        super().__init__(message)


class RequestError(IBWebError):
    """The gateway answered with a non-2xx status."""

    def __init__(
        self,
        message: str = "",
        status_code: int | None = None,
        url: str = "",
        method: str = "",
        response_body: object = None,
    ) -> None:
        self.status_code, self.url, self.method, self.response_body = status_code, url, method, response_body
        super().__init__(message or f"HTTP {status_code} {method} {url}")


class RateLimitError(RequestError):
    """HTTP 429 that survived every retry. The job queue reads `status_code` to back off."""


class AuthenticationError(IBWebError):
    """The gateway is unreachable, not installed, or the login did not complete."""


class ValidationError(IBWebError, ValueError):
    """A bad argument (empty id, empty list). A ValueError, so callers can treat it as bad input."""
