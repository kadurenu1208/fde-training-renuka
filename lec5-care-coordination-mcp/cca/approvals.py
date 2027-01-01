"""Pending write requests and signed, single-use approvals (FR-06, FR-07, FR-08, FR-13, BR-01, SEC-09..11).

The model can only *prepare* a request. A person approves it outside the model (approve.py), which
produces an approval token bound to the exact parameters (hash), the approver, a 15-minute expiry and
a one-time nonce. The write service checks all of that before it books or refers, and a repeat of an
executed request returns the original confirmation instead of acting twice (idempotency).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import os
import secrets
import threading
import time
from pathlib import Path
from typing import Any

from cca.settings import Settings

_lock = threading.Lock()


class ApprovalError(Exception):
    pass


def params_hash(params: dict[str, Any]) -> str:
    return hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()


class RequestStore:
    def __init__(self, settings: Settings):
        self.path = settings.state_dir / "requests.json"
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def _load(self) -> dict[str, Any]:
        return json.loads(self.path.read_text()) if self.path.exists() else {}

    def _save(self, data: dict[str, Any]) -> None:
        self.path.write_text(json.dumps(data, indent=2))

    def create(self, kind: str, params: dict[str, Any], prepared_by: str, summary: str) -> dict[str, Any]:
        with _lock:
            data = self._load()
            request_id = f"wrq_{secrets.token_hex(6)}"
            data[request_id] = {
                "request_id": request_id, "kind": kind, "params": params, "params_hash": params_hash(params),
                "summary": summary, "prepared_by": prepared_by, "prepared_at": time.time(), "status": "pending_approval",
            }
            self._save(data)
            return data[request_id]

    def get(self, request_id: str) -> dict[str, Any] | None:
        return self._load().get(request_id)

    def list(self, status: str | None = None) -> list[dict[str, Any]]:
        return [r for r in self._load().values() if status is None or r["status"] == status]

    def update(self, request_id: str, **changes: Any) -> dict[str, Any]:
        with _lock:
            data = self._load()
            data[request_id].update(changes)
            self._save(data)
            return data[request_id]


class ApprovalSigner:
    """HMAC-SHA256 signer. The key lives with the approval CLI and write service, never in the MCP servers
    the model talks to. Production: a KMS asymmetric key (threat model SEC-10)."""

    def __init__(self, settings: Settings):
        self.ttl_s = settings.approval_ttl_s
        self._used_path = settings.state_dir / "used_approvals.json"
        self._key = self._load_key(settings.state_dir / "approval.key")

    @staticmethod
    def _load_key(path: Path) -> bytes:
        if env := os.environ.get("CCA_APPROVAL_KEY"):
            return env.encode()
        if not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(secrets.token_bytes(32))
            path.chmod(0o600)
        return path.read_bytes()

    def issue(self, request: dict[str, Any], approver: str, now: float | None = None) -> str:
        payload = {
            "request_id": request["request_id"],
            "params_hash": request["params_hash"],
            "approver": approver,
            "expires_at": (time.time() if now is None else now) + self.ttl_s,
            "nonce": secrets.token_hex(8),
        }
        body = base64.urlsafe_b64encode(json.dumps(payload, sort_keys=True).encode()).decode()
        sig = hmac.new(self._key, body.encode(), hashlib.sha256).hexdigest()
        return f"{body}.{sig}"

    def verify(self, token: str, request: dict[str, Any], now: float | None = None) -> dict[str, Any]:
        """Return the payload if the token is genuine, unexpired, for this exact request and unused."""
        try:
            body, sig = token.rsplit(".", 1)
        except ValueError:
            raise ApprovalError("malformed approval") from None
        expected = hmac.new(self._key, body.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig, expected):
            raise ApprovalError("approval signature invalid")
        payload = json.loads(base64.urlsafe_b64decode(body))
        if payload["request_id"] != request["request_id"]:
            raise ApprovalError("approval is for a different request")
        if payload["params_hash"] != params_hash(request["params"]):
            raise ApprovalError("request parameters changed after approval")
        if (time.time() if now is None else now) > payload["expires_at"]:
            raise ApprovalError("approval expired")
        return payload

    def consume(self, nonce: str) -> None:
        with _lock:
            used = json.loads(self._used_path.read_text()) if self._used_path.exists() else []
            if nonce in used:
                raise ApprovalError("approval already used")
            used.append(nonce)
            self._used_path.write_text(json.dumps(used))
