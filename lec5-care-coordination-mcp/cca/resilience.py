"""Timeouts, retry with exponential backoff and a circuit breaker for backend calls (FR-15, NFR-07)."""

from __future__ import annotations

import asyncio
import random
import time
from collections.abc import Awaitable, Callable
from typing import TypeVar

T = TypeVar("T")


class BackendUnavailable(Exception):
    """A backend failed in a way worth retrying (timeout, 5xx, connection refused)."""


class CircuitOpen(BackendUnavailable):
    pass


class CircuitBreaker:
    """Opens after `threshold` consecutive failures; lets one trial call through after `reset_after_s`."""

    def __init__(self, threshold: int = 3, reset_after_s: float = 30.0, clock: Callable[[], float] = time.monotonic):
        self.threshold = threshold
        self.reset_after_s = reset_after_s
        self._clock = clock
        self.failures = 0
        self.opened_at: float | None = None

    @property
    def state(self) -> str:
        if self.opened_at is None:
            return "closed"
        return "half_open" if self._clock() - self.opened_at >= self.reset_after_s else "open"

    def before_call(self) -> None:
        if self.state == "open":
            raise CircuitOpen("circuit open")

    def on_success(self) -> None:
        self.failures = 0
        self.opened_at = None

    def on_failure(self) -> None:
        self.failures += 1
        if self.state == "half_open" or self.failures >= self.threshold:
            self.opened_at = self._clock()


async def call_backend(
    fn: Callable[[], Awaitable[T]],
    *,
    breaker: CircuitBreaker,
    timeout_s: float,
    attempts: int = 3,
    base_delay_s: float = 0.1,
) -> T:
    """Call `fn` with a per-attempt timeout, retrying transient failures with jittered backoff."""
    last: Exception | None = None
    for attempt in range(attempts):
        breaker.before_call()
        try:
            result = await asyncio.wait_for(fn(), timeout=timeout_s)
        except (TimeoutError, BackendUnavailable) as exc:
            breaker.on_failure()
            last = exc
            if attempt < attempts - 1:
                await asyncio.sleep(base_delay_s * (2**attempt) * (0.5 + random.random()))  # noqa: S311
            continue
        breaker.on_success()
        return result
    raise BackendUnavailable(str(last) or type(last).__name__)
