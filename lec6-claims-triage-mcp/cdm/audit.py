"""Append-only audit: one record per call, written in the same transaction as the call's effects (SEC-19).

Records hold identifiers, hashes, counts and outcome codes only; never unmasked values, document text or
payloads. If the insert fails, the caller rolls back the call's effects and returns AUDIT_UNAVAILABLE.

Implements: T-010, SEC-19.
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
import sys
from typing import Any, TextIO

from cdm.settings import Settings

FIELDS = ("ts", "request_id", "trace_id", "client_id", "tool", "claim_number", "args_sha256", "result_code",
          "masks_applied", "token_hash_prefix", "approver_sub", "legacy_reference", "latency_ms", "detail")


class AuditUnavailable(Exception):
    pass


def args_sha256(args: Any) -> str:
    return hashlib.sha256(json.dumps(args, sort_keys=True, separators=(",", ":"), default=str).encode()).hexdigest()


class Audit:
    def __init__(self, conn: sqlite3.Connection, settings: Settings, stream: TextIO | None = None) -> None:
        self.conn = conn
        self.settings = settings
        self.stream = stream or sys.stdout

    def insert(self, record: dict[str, Any]) -> dict[str, Any]:
        """Insert inside the caller's open transaction. Raises AuditUnavailable on any failure."""
        row = {k: record.get(k) for k in FIELDS}
        if isinstance(row["masks_applied"], dict):
            row["masks_applied"] = json.dumps(row["masks_applied"], sort_keys=True)
        try:
            if self.settings.faults.get("audit_down"):
                raise sqlite3.OperationalError("audit store unavailable (injected)")
            self.conn.execute(
                f"INSERT INTO audit_log ({', '.join(FIELDS)}) VALUES ({', '.join('?' for _ in FIELDS)})",  # noqa: S608
                [row[k] for k in FIELDS],
            )
        except sqlite3.Error as exc:
            raise AuditUnavailable(str(exc)) from exc
        return row

    def emit(self, row: dict[str, Any]) -> None:
        """Mirror a committed record to stdout as one JSON line."""
        print(json.dumps({"audit": row}, sort_keys=True), file=self.stream, flush=True)
