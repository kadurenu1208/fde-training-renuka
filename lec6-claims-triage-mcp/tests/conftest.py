"""Shared fixtures: a fresh seeded SQLite file per test, a fixed clock, and in-memory clients per caller."""

from __future__ import annotations

import json
import re
import sqlite3
import unicodedata
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from mcp import Client

from cdm.auth import mint_assertion
from cdm.server import ClaimsDataServer, create_server
from cdm.settings import Settings

NOW = datetime(2027, 1, 2, 12, 0, tzinfo=UTC)
CALLER_KEY = b"lab-caller-key-" + b"x" * 32
APPROVER_KEY = b"lab-approver-key-" + b"y" * 32

# Raw identifiers present in the seed data (SEC-13 leak scans look for these and their last 4 digits).
SEEDED_RAW = ["987-65-4321", "987-65-4322", "987-65-4323", "91-2345678", "94-7654321", "93-1112223", "95-5556667",
              "96-8889990", "97-1231234", "000123456789", "011000015", "5555555555554444", "4111 1111 1111 1111",
              "912-74-5678"]


class Clock:
    def __init__(self, now: datetime = NOW) -> None:
        self.now = now

    def __call__(self) -> datetime:
        return self.now


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def sleeps() -> list[float]:
    return []


@pytest.fixture
def settings(tmp_path: Path, clock: Clock, sleeps: list[float]) -> Settings:
    async def fake_sleep(s: float) -> None:
        sleeps.append(s)

    return Settings(db_path=str(tmp_path / "claims.db"), caller_key=CALLER_KEY, approver_key=APPROVER_KEY,
                    clock=clock, sleep=fake_sleep, write_backoff_s=(1.0, 4.0, 16.0))


@pytest.fixture
def servers(settings: Settings) -> Iterator[Callable[[str], ClaimsDataServer]]:
    """One server per caller identity, all on the same database file."""
    cache: dict[str, ClaimsDataServer] = {}

    def get(caller: str) -> ClaimsDataServer:
        if caller not in cache:
            cache[caller] = create_server(settings, fixed_caller=caller)
        return cache[caller]

    yield get
    for server in cache.values():
        server.conn.close()


@pytest.fixture
def call(servers: Callable[[str], ClaimsDataServer]) -> Callable[..., Any]:
    async def _call(caller: str, tool: str, args: dict[str, Any]) -> tuple[bool, dict[str, Any]]:
        async with Client(servers(caller)) as c:
            r = await c.call_tool(tool, args)
            return bool(r.is_error), r.structured_content or {}

    return _call


@pytest.fixture
def db(settings: Settings, servers: Callable[[str], ClaimsDataServer]) -> Iterator[sqlite3.Connection]:
    servers("jobs")  # make sure the database exists and is seeded
    conn = sqlite3.connect(settings.db_path, isolation_level=None)
    conn.row_factory = sqlite3.Row
    yield conn
    conn.close()


def assertion(sub: str = "adj.kim", **kw: Any) -> str:
    return mint_assertion(APPROVER_KEY, sub, now=int(NOW.timestamp()), **kw)


# -- an independent leak detector (deliberately not the masking module's own code) -----------------------

_RUN = re.compile(r"[0-9](?:[\s.\-]{0,3}[0-9])*")


def digit_runs(text: str) -> list[str]:
    t = unicodedata.normalize("NFKC", text)
    t = "".join(ch for ch in t if ch not in "\u200b\u200c\u200d\u2060\ufeff\u00ad" and unicodedata.category(ch) != "Cf")
    return [re.sub(r"[^0-9]", "", m.group()) for m in _RUN.finditer(t)]


def leaks(result: Any, raw_values: list[str]) -> list[str]:
    """Raw identifier digits (or their last 4 as a whole run) found anywhere in a result."""
    text = json.dumps(result, ensure_ascii=False)
    runs = digit_runs(text)
    found = []
    for raw in raw_values:
        d = re.sub(r"[^0-9]", "", raw)
        if any(d in r for r in runs):
            found.append(raw)
        elif any(r == d[-4:] for r in runs):
            found.append(raw + " (last 4)")
    return found
