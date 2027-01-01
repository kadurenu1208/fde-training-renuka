"""Tool error codes with static, actionable messages (API spec section 6.3).

Messages never echo input values, SQL, stack traces or hostnames (SEC-09, SEC-10).

Implements: T-014, SEC-09, SEC-10, SEC-17 (single generic refusal).
"""

from __future__ import annotations

from typing import Any

MESSAGES: dict[str, tuple[bool, str]] = {
    "FORBIDDEN": (False, "This tool is not available to your service identity."),
    "VALIDATION_ERROR": (False, "Arguments do not match the tool's input schema. See field_errors, fix the listed fields and call again."),
    "CLAIM_NOT_FOUND": (False, "No claim matches claim_number. Use a claim number from list_new_claims or from this run's canonical record."),
    "DOCUMENT_NOT_FOUND": (False, "The document does not exist for this claim. Use a document_id returned by list_documents for the same claim."),
    "DOCUMENT_WITHHELD": (False, "This document is withheld (reason in availability from list_documents) and cannot be read. Continue without it, or route the claim to the manual queue with MASKING_INCOMPLETE if it is needed."),
    "RESPONSE_TOO_LARGE": (False, "The response would exceed 1 MB. Request a smaller page range or a lower limit."),
    "RATE_LIMITED": (True, "Rate limit for your service identity reached. Retry after retry_after_seconds."),
    "LEGACY_UNAVAILABLE": (True, "The claims system is temporarily unavailable. Retry with backoff (1 s, 4 s, 16 s); after 3 failures route the claim to the manual queue with RETRY_EXHAUSTED."),
    "OCR_UNAVAILABLE": (True, "Text extraction is temporarily unavailable. Retry with backoff; after 3 failures route to the manual queue with RETRY_EXHAUSTED."),
    "AUDIT_UNAVAILABLE": (True, "The call was not performed because it could not be audited. Retry shortly."),
    "CLAIM_STATE_CONFLICT": (False, "The claim's state does not allow this operation (for example, it is closed). Do not retry; a supervisor handles it in the claims system."),
    "APPROVER_ASSERTION_INVALID": (False, "The approver assertion is missing, expired, for the wrong audience or lacks an approving role. Obtain a fresh assertion for the approving user and call again."),
    "PAYLOAD_INVALID": (False, "The write-back payload does not match the write schema. See field_errors."),
    "PAYLOAD_CONTAINS_HIGH_RISK_IDENTIFIER": (False, "A payload field contains a value that matches an SSN/TIN, bank, routing or card pattern. Remove it; these values are never written back."),
    "ASSIGNMENT_NOT_ALLOWED": (False, "assignment is not in the configured assignment list."),
    "ALREADY_COMMITTED": (False, "This claim and package version is already written back. The original receipt is attached; no new preview was issued."),
    "WRITEBACK_REFUSED": (False, "The approval token is not valid for this commit. Call prepare_writeback again and have the approver confirm the new preview."),
    "WRITE_FAILED": (False, "The claims system did not accept the write after 3 attempts. Nothing was written. Keep the approval, alert operations, and prepare again when the claims system is back."),
    "INTERNAL": (False, "Internal error. Quote request_id to the platform team."),
}


class ToolFailure(Exception):
    """A contract error. ``detail`` goes only to the audit record, never to the caller."""

    def __init__(
        self,
        code: str,
        *,
        field_errors: list[dict[str, str]] | None = None,
        retry_after_seconds: int | None = None,
        receipt: dict[str, Any] | None = None,
        detail: str | None = None,
    ) -> None:
        super().__init__(code)
        assert code in MESSAGES, code
        self.code = code
        self.field_errors = field_errors
        self.retry_after_seconds = retry_after_seconds
        self.receipt = receipt
        self.detail = detail

    def body(self, request_id: str) -> dict[str, Any]:
        retryable, message = MESSAGES[self.code]
        err: dict[str, Any] = {"code": self.code, "message": message, "retryable": retryable, "request_id": request_id}
        if self.retry_after_seconds is not None:
            err["retry_after_seconds"] = self.retry_after_seconds
        if self.field_errors:
            err["field_errors"] = self.field_errors
        if self.receipt is not None:
            err["receipt"] = self.receipt
        return {"error": err}
