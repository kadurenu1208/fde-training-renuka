"""The controls every tool call goes through: audit (fail closed), identity, pinning, resilient backend calls.

In the HLSA these live in the Tool Gateway (ADR-02). In this local slice each server owns one Guard.
"""

from __future__ import annotations

from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from typing import Any, TypeVar

from mcp.server.mcpserver.exceptions import ToolError

from cca.audit import AuditLog
from cca.identity import Panels, TokenVault
from cca.resilience import BackendUnavailable, CircuitBreaker, call_backend
from cca.settings import Settings

T = TypeVar("T")


class Guard:
    def __init__(self, settings: Settings, server: str):
        self.settings = settings
        self.server = server
        self.user = settings.user
        self.audit = AuditLog(settings.state_dir / "audit.jsonl")
        self.vault = TokenVault(settings)
        self.panels = Panels(settings)
        self.breakers: dict[str, CircuitBreaker] = {}

    @asynccontextmanager
    async def tool_call(self, tool: str, params: dict[str, Any]) -> AsyncIterator[dict[str, Any]]:
        """Audit one tool call. Refusals and failures are recorded too; if the audit write fails, the
        exception propagates and the caller returns nothing (fail closed)."""
        extra: dict[str, Any] = {}
        try:
            yield extra
        except ToolError as exc:
            self.audit.record(user=self.user, server=self.server, tool=tool, params=params,
                              outcome="refused", detail=str(exc), extra=extra)
            raise
        except Exception as exc:
            self.audit.record(user=self.user, server=self.server, tool=tool, params=params,
                              outcome="error", detail=type(exc).__name__, extra=extra)
            raise
        self.audit.record(user=self.user, server=self.server, tool=tool, params=params, outcome="ok", extra=extra)

    def require_patient(self, patient_id: str) -> None:
        self.panels.require(self.user, patient_id)

    async def call(self, system: str, fn: Callable[[str], Awaitable[T]]) -> T:
        """Call a backend as the current user, with timeout, retry and circuit breaker."""
        token = self.vault.token_for(self.user, system)
        breaker = self.breakers.setdefault(system, CircuitBreaker())
        return await call_backend(lambda: fn(token), breaker=breaker, timeout_s=self.settings.backend_timeout_s)

    async def call_or_unavailable(self, system: str, fn: Callable[[str], Awaitable[T]]) -> tuple[T | None, bool]:
        """Like `call`, but returns (None, False) when the backend is down so callers can degrade."""
        try:
            return await self.call(system, fn), True
        except BackendUnavailable:
            return None, False
