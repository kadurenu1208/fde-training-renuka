"""Runtime settings, read from environment variables only.

In production the acting user comes from a verified, short-lived user assertion checked by the Tool
Gateway (SEC-07). In this local slice each MCP server is started for one coordinator, so the user
comes from CCA_USER, and the gateway checks live in the servers themselves.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class Settings:
    user: str
    data_dir: Path = ROOT / "data"
    state_dir: Path = ROOT / "state"
    today: date = field(default_factory=date.today)
    # Fault injection for demos and tests: systems that are down, and per-system latency in seconds.
    down: frozenset[str] = frozenset()
    slow: dict[str, float] = field(default_factory=dict)
    backend_timeout_s: float = 2.0
    approval_ttl_s: int = 15 * 60

    @classmethod
    def from_env(cls) -> Settings:
        user = os.environ.get("CCA_USER", "").strip()
        if not user:
            raise SystemExit("Set CCA_USER to the coordinator this server acts for, e.g. CCA_USER=coord.alice")
        slow = {}
        for item in filter(None, os.environ.get("CCA_SLOW", "").split(",")):
            name, _, secs = item.partition(":")
            slow[name.strip()] = float(secs or 5)
        return cls(
            user=user,
            state_dir=Path(os.environ.get("CCA_STATE_DIR", ROOT / "state")),
            down=frozenset(s.strip() for s in os.environ.get("CCA_DOWN", "").split(",") if s.strip()),
            slow=slow,
        )
