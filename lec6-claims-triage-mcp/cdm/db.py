"""SQLite stand-in for the legacy claims system, plus the server's own token, receipt and audit tables.

The ``claims`` table deliberately carries protected-characteristic columns and one unknown legacy column so
tests can prove the field allow-lists drop them (SEC-12). The audit table is append-only (SEC-19).

Implements: T-007, T-010, SEC-12 (test fixtures), SEC-17 (token store), SEC-19 (append-only audit), SEC-23 (file mode 0600).
"""

from __future__ import annotations

import json
import os
import sqlite3
from pathlib import Path
from typing import Any

SEED_FILE = Path(__file__).resolve().parent.parent / "data" / "seed.json"

SCHEMA = """
CREATE TABLE IF NOT EXISTS claims (
  claim_number TEXT PRIMARY KEY, policy_number TEXT, line_of_business TEXT, jurisdiction_state TEXT,
  loss_date TEXT, reported_at TEXT NOT NULL, created_at TEXT NOT NULL, loss_description TEXT,
  reported_amount TEXT, currency TEXT DEFAULT 'USD',
  bodily_injury INTEGER, attorney_involved INTEGER, litigation INTEGER, intake_fraud_indicator INTEGER,
  status TEXT NOT NULL DEFAULT 'open', queue TEXT NOT NULL DEFAULT 'NEW', assignment TEXT DEFAULT 'UNASSIGNED',
  triage_summary TEXT, coverage_indication TEXT, next_actions TEXT,
  acknowledged_at TEXT, decision_recorded_at TEXT, paid_amount TEXT, version INTEGER NOT NULL DEFAULT 1,
  payee_bank_account TEXT, payee_routing TEXT, card_on_file TEXT,
  race TEXT, ethnicity TEXT, religion TEXT, gender TEXT, marital_status TEXT, date_of_birth TEXT, disability TEXT,
  legacy_misc TEXT
);
CREATE TABLE IF NOT EXISTS parties (
  claim_number TEXT NOT NULL, party_ref TEXT NOT NULL, role TEXT NOT NULL, name TEXT NOT NULL,
  addr_line1 TEXT, addr_line2 TEXT, city TEXT, state TEXT, zip TEXT, phone TEXT, email TEXT,
  tax_id TEXT, tax_id_type TEXT, PRIMARY KEY (claim_number, party_ref)
);
CREATE TABLE IF NOT EXISTS documents (
  document_id TEXT PRIMARY KEY, claim_number TEXT NOT NULL, file_name TEXT NOT NULL, title TEXT,
  legacy_type TEXT, mime_type TEXT NOT NULL, page_count INTEGER, size_bytes INTEGER NOT NULL,
  received_at TEXT NOT NULL, storage_path TEXT
);
CREATE TABLE IF NOT EXISTS document_pages (
  document_id TEXT NOT NULL, page INTEGER NOT NULL, text TEXT NOT NULL, ocr_confidence REAL,
  PRIMARY KEY (document_id, page)
);
CREATE TABLE IF NOT EXISTS manual_queue_events (
  claim_number TEXT NOT NULL, run_id TEXT NOT NULL, reason_code TEXT NOT NULL, note TEXT,
  routed_at TEXT NOT NULL, legacy_reference TEXT NOT NULL, PRIMARY KEY (claim_number, run_id)
);
CREATE TABLE IF NOT EXISTS writeback_tokens (
  token_sha256 TEXT PRIMARY KEY, client_id TEXT NOT NULL, approver_sub TEXT NOT NULL, claim_number TEXT NOT NULL,
  package_version INTEGER NOT NULL, payload_sha256 TEXT NOT NULL, legacy_record_version INTEGER NOT NULL,
  payload TEXT NOT NULL, state TEXT NOT NULL, issued_at TEXT NOT NULL, expires_at TEXT NOT NULL,
  receipt TEXT, refuse_reason TEXT
);
CREATE TABLE IF NOT EXISTS writeback_receipts (idempotency_key TEXT PRIMARY KEY, receipt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS legacy_counter (id INTEGER PRIMARY KEY CHECK (id = 1), n INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS audit_log (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, request_id TEXT NOT NULL, trace_id TEXT,
  client_id TEXT, tool TEXT, claim_number TEXT, args_sha256 TEXT, result_code TEXT NOT NULL,
  masks_applied TEXT, token_hash_prefix TEXT, approver_sub TEXT, legacy_reference TEXT, latency_ms INTEGER,
  detail TEXT
);
CREATE TRIGGER IF NOT EXISTS audit_no_update BEFORE UPDATE ON audit_log
  BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
CREATE TRIGGER IF NOT EXISTS audit_no_delete BEFORE DELETE ON audit_log
  BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END;
INSERT OR IGNORE INTO legacy_counter (id, n) VALUES (1, 980);
"""


def connect(path: str, *, seed: Path | None = SEED_FILE) -> sqlite3.Connection:
    """Open (and on first use create and seed) the database. Autocommit mode: callers BEGIN explicitly."""
    fresh = path == ":memory:" or not Path(path).exists()
    if fresh and path != ":memory:":
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(path, os.O_CREAT | os.O_WRONLY, 0o600)
        os.close(fd)
    conn = sqlite3.connect(path, isolation_level=None, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.executescript(SCHEMA)
    if path != ":memory:":
        os.chmod(path, 0o600)
    if fresh and seed is not None:
        load_seed(conn, json.loads(seed.read_text()))
    return conn


def _insert(conn: sqlite3.Connection, table: str, row: dict[str, Any]) -> None:
    cols = ", ".join(row)
    conn.execute(f"INSERT INTO {table} ({cols}) VALUES ({', '.join('?' for _ in row)})", list(row.values()))  # noqa: S608 (column names from our own fixture keys)


def load_seed(conn: sqlite3.Connection, data: dict[str, Any]) -> None:
    conn.execute("BEGIN")
    for claim in data["claims"]:
        claim = dict(claim)
        parties = claim.pop("parties", [])
        documents = claim.pop("documents", [])
        _insert(conn, "claims", claim)
        for p in parties:
            _insert(conn, "parties", {"claim_number": claim["claim_number"], **p})
        for d in documents:
            d = dict(d)
            pages = d.pop("pages", [])
            _insert(conn, "documents", {"claim_number": claim["claim_number"], **d})
            for i, page in enumerate(pages, start=1):
                _insert(conn, "document_pages", {"document_id": d["document_id"], "page": i, **page})
    conn.execute("COMMIT")


def next_legacy_reference(conn: sqlite3.Connection) -> str:
    conn.execute("UPDATE legacy_counter SET n = n + 1 WHERE id = 1")
    n = conn.execute("SELECT n FROM legacy_counter WHERE id = 1").fetchone()[0]
    return f"LGW-{n:06d}"
