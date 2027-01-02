"""Bounded recovery for malformed executor file-block responses."""
from __future__ import annotations

from collections.abc import Callable
from typing import TypeVar

T = TypeVar("T")


class ExecutorFormatExhausted(RuntimeError):
    """The executor failed to provide parseable file replacements after bounded retries."""

    def __init__(self, errors: list[str]):
        self.errors = errors
        super().__init__(
            f"Executor file response remained malformed after {len(errors)} attempts: "
            + " | ".join(errors)
        )


def apply_with_format_recovery(
    initial_reply: str,
    apply_reply: Callable[[str], T],
    request_retry: Callable[[int, str], str],
    max_attempts: int = 3,
) -> tuple[T, list[str]]:
    """Apply the first valid response; retry only parser failures, never semantic rejections."""
    if max_attempts < 1 or max_attempts > 5:
        raise ValueError("max_attempts must be between 1 and 5")
    errors: list[str] = []
    reply = initial_reply
    for attempt in range(1, max_attempts + 1):
        try:
            return apply_reply(reply), errors
        except Exception as exc:
            # Import lazily so the helper remains lightweight and testable.
            try:
                from .response_parser import ResponseFormatError
            except ImportError:
                from response_parser import ResponseFormatError
            if not isinstance(exc, ResponseFormatError):
                raise
            errors.append(f"attempt {attempt}: {type(exc).__name__}: {exc}")
            if attempt == max_attempts:
                raise ExecutorFormatExhausted(errors) from exc
            reply = request_retry(attempt, errors[-1])
    raise ExecutorFormatExhausted(errors)
