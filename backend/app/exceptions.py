"""Typed application exceptions with optional retry metadata."""

from __future__ import annotations


class PaperstackError(Exception):
    def __init__(self, message: str, retry_after: int | float | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.retry_after = retry_after


class ArxivError(PaperstackError):
    pass


class LLMError(PaperstackError):
    pass


class EmbeddingError(PaperstackError):
    pass


class RateLimitError(PaperstackError):
    pass


class JobError(PaperstackError):
    pass


__all__ = [
    "PaperstackError",
    "ArxivError",
    "LLMError",
    "EmbeddingError",
    "RateLimitError",
    "JobError",
]
