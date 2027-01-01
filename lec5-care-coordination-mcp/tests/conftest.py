from __future__ import annotations

from dataclasses import replace
from typing import Any

import pytest
from mcp import Client

from cca import ehr_server, scheduling_server
from cca.audit import AuditLog
from cca.settings import Settings


@pytest.fixture
def settings(tmp_path) -> Settings:
    return Settings(user="coord.alice", state_dir=tmp_path, backend_timeout_s=0.3)


@pytest.fixture
def make_settings(tmp_path):
    def _make(**changes: Any) -> Settings:
        return replace(Settings(user="coord.alice", state_dir=tmp_path, backend_timeout_s=0.3), **changes)
    return _make


@pytest.fixture
def audit(settings) -> AuditLog:
    return AuditLog(settings.state_dir / "audit.jsonl")


async def call(server, tool: str, args: dict[str, Any] | None = None):
    async with Client(server) as client:
        return await client.call_tool(tool, args or {})


@pytest.fixture
def ehr(settings):
    return ehr_server.create_server(settings)


@pytest.fixture
def sched(settings):
    return scheduling_server.create_server(settings)
