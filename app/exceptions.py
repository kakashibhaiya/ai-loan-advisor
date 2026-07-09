"""Domain-level exceptions, decoupled from the web layer.

Raised by services/core; translated into HTTP responses by handlers in ``app.main``.
"""

from __future__ import annotations


class AppError(Exception):
    """Base class for expected application errors."""


class LLMServiceError(AppError):
    """The upstream LLM wrapper failed or returned an unexpected payload."""


class AuthError(AppError):
    """Missing or invalid session token."""


class ProfileRequiredError(AppError):
    """A chat was attempted before a recommendation profile was submitted."""
