"""Runtime settings, from environment variables and mounted secret files only (SEC-21).

Implements: T-012, T-028, T-029, SEC-20 (limits), SEC-21 (secrets from files), SEC-22 (origins/hosts).
"""

from __future__ import annotations

import os
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import anyio

CALLERS = ("intake", "triage-graph", "review-approval", "jobs")
AUDIENCE = "claims-data-mcp"
ISSUER = "cdm-lab-issuer"


def _read_secret(path: str) -> bytes:
    data = Path(path).read_bytes().strip()
    if len(data) < 32:
        raise ValueError(f"secret file {path} is too short (need >= 32 bytes)")
    return data


def _list(name: str, default: str) -> list[str]:
    return [v.strip() for v in os.environ.get(name, default).split(",") if v.strip()]


@dataclass
class Settings:
    db_path: str
    caller_key: bytes
    approver_key: bytes
    allowed_origins: list[str] = field(default_factory=list)
    allowed_hosts: list[str] = field(default_factory=lambda: ["127.0.0.1:*", "localhost:*", "claims-data-mcp:*"])
    rate_limit_default: int = 60
    rate_limit_per_caller: dict[str, int] = field(default_factory=lambda: {"triage-graph": 600})
    ocr_min_confidence: float = 0.80
    assignments: tuple[str, ...] = ("UNASSIGNED", "DESK_ADJUSTER", "FIELD_ADJUSTER", "COMPLEX_UNIT", "LARGE_LOSS_UNIT")
    token_ttl_s: int = 900
    write_backoff_s: tuple[float, ...] = (1.0, 4.0, 16.0)
    clock: Callable[[], datetime] = field(default=lambda: datetime.now(UTC))
    monotonic: Callable[[], float] = field(default=time.monotonic)
    sleep: Callable[[float], Awaitable[None]] = field(default=anyio.sleep)
    # Fault injection for tests and demos: {"legacy_down": bool, "write_fail": int (attempts to fail)}.
    faults: dict[str, object] = field(default_factory=dict)

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            db_path=os.environ.get("CDM_DB_PATH", "/data/claims.db"),
            caller_key=_read_secret(os.environ.get("CDM_CALLER_KEY_FILE", "/run/secrets/caller_jwt_key")),
            approver_key=_read_secret(os.environ.get("CDM_APPROVER_KEY_FILE", "/run/secrets/approver_jwt_key")),
            allowed_origins=_list("CDM_ALLOWED_ORIGINS", ""),
            allowed_hosts=_list("CDM_ALLOWED_HOSTS", "127.0.0.1:*,localhost:*,claims-data-mcp:*"),
            rate_limit_default=int(os.environ.get("CDM_RATE_LIMIT_DEFAULT", "60")),
            rate_limit_per_caller={"triage-graph": int(os.environ.get("CDM_RATE_LIMIT_TRIAGE_GRAPH", "600"))},
            ocr_min_confidence=float(os.environ.get("CDM_OCR_MIN_CONFIDENCE", "0.80")),
        )

    def now(self) -> datetime:
        return self.clock()
