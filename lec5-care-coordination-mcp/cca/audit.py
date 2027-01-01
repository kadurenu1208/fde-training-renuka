"""Append-only audit log with a hash chain (FR-10, NFR-04, NFR-05, SEC-16, SEC-17).

One record per tool call, including refusals and failures. Each record carries the hash of the
previous one, so any edit or deletion breaks `verify()`. Writes fail closed: if the record cannot be
written, the caller must not return data or perform the action.

Parameters are minimised: the patient ID is kept, everything else is stored as a hash.
"""

from __future__ import annotations

import hashlib
import json
import os
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

GENESIS = "0" * 64


class AuditWriteError(RuntimeError):
    pass


def _digest(value: Any) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, default=str).encode()).hexdigest()


class AuditLog:
    def __init__(self, path: Path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)

    def _last_hash(self) -> str:
        if not self.path.exists():
            return GENESIS
        last = GENESIS
        with self.path.open() as f:
            for line in f:
                if line.strip():
                    last = json.loads(line)["hash"]
        return last

    def record(self, *, user: str, server: str, tool: str, params: dict[str, Any], outcome: str,
               detail: str = "", extra: dict[str, Any] | None = None) -> dict[str, Any]:
        entry = {
            "ts": datetime.now(UTC).isoformat(timespec="milliseconds"),
            "user": user,
            "server": server,
            "tool": tool,
            "patient_id": params.get("patient_id"),
            "params_hash": _digest({k: v for k, v in params.items() if k != "patient_id"}),
            "outcome": outcome,  # ok | refused | error
            "detail": detail[:200],
            **(extra or {}),
            "prev_hash": self._last_hash(),
        }
        entry["hash"] = _digest(entry)
        try:
            with self.path.open("a") as f:
                f.write(json.dumps(entry) + "\n")
                f.flush()
                os.fsync(f.fileno())
        except OSError as exc:
            raise AuditWriteError("Audit record could not be written; call refused (fail closed).") from exc
        return entry

    def entries(self) -> list[dict[str, Any]]:
        if not self.path.exists():
            return []
        return [json.loads(line) for line in self.path.read_text().splitlines() if line.strip()]

    def verify(self) -> tuple[bool, str]:
        prev = GENESIS
        for i, entry in enumerate(self.entries()):
            body = {k: v for k, v in entry.items() if k != "hash"}
            if entry["prev_hash"] != prev:
                return False, f"chain broken at record {i}"
            if _digest(body) != entry["hash"]:
                return False, f"record {i} was modified"
            prev = entry["hash"]
        return True, "ok"
