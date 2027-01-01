"""Write tools service: performs `book` and `refer`, only with a valid human approval.

Not an MCP server and not reachable by the model (HLSA ADR: writes sit outside the model's tool set).
It runs as the approver, with the approver's own token for the target system (FR-09), audits before and
after the write (fail closed), and returns the original confirmation if the same request is repeated
(FR-13 idempotency).
"""

from __future__ import annotations

from typing import Any

from cca.approvals import ApprovalError, ApprovalSigner, RequestStore
from cca.audit import AuditLog
from cca.backends import ReferralBackend, SchedulingBackend
from cca.identity import TokenVault
from cca.settings import Settings


class WriteService:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.requests = RequestStore(settings)
        self.signer = ApprovalSigner(settings)
        self.audit = AuditLog(settings.state_dir / "audit.jsonl")
        self.vault = TokenVault(settings)

    def _audit(self, request: dict[str, Any], approver: str, outcome: str, detail: str = "") -> None:
        self.audit.record(
            user=approver, server="write_service", tool=request["kind"], params=request["params"], outcome=outcome,
            detail=detail, extra={"request_id": request["request_id"], "prepared_by": request["prepared_by"]},
        )

    async def execute(self, request_id: str, approval_token: str) -> dict[str, Any]:
        request = self.requests.get(request_id)
        if request is None:
            raise ApprovalError(f"unknown request {request_id}")
        if request["status"] == "executed":
            # Idempotent repeat: a genuine approval for this request gets the original result, no second write.
            self.signer.verify(approval_token, request, now=0)
            return request["result"]
        if request["status"] != "approved":
            self._audit(request, "unknown", "refused", f"request is {request['status']}")
            raise ApprovalError(f"request is {request['status']}, not approved")
        try:
            payload = self.signer.verify(approval_token, request)
        except ApprovalError as exc:
            self._audit(request, "unknown", "refused", str(exc))
            raise
        approver = payload["approver"]
        self.signer.consume(payload["nonce"])
        self._audit(request, approver, "attempt")  # fail closed: no write if this cannot be recorded

        params = request["params"]
        try:
            if request["kind"] == "book":
                backend = SchedulingBackend(params["system"], self.settings)
                token = self.vault.token_for(approver, params["system"])
                result = await backend.book(token, params["slot_id"], params["patient_id"], request_id)
            elif request["kind"] == "refer":
                token = self.vault.token_for(approver, "referral")
                result = await ReferralBackend(self.settings).create(token, params, request_id)
            else:
                raise ApprovalError(f"unknown request kind {request['kind']}")
        except Exception as exc:
            self._audit(request, approver, "error", f"{type(exc).__name__}: {exc}")
            self.requests.update(request_id, status="failed", error=str(exc))
            raise
        self.requests.update(request_id, status="executed", approver=approver, result=result)
        self._audit(request, approver, "ok")
        return result
