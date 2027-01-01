"""Two-step write-back: prepare (preview + single-use token) and commit (writes only the stored payload).

The token is 256-bit CSPRNG, returned once, stored only as SHA-256, bound to caller, approver, claim, package
version, payload hash and legacy record version, and expires 15 minutes after issue. Every refusal at commit is
one generic WRITEBACK_REFUSED; the specific reason goes to the audit record only.

Implements: T-025, T-026, SEC-05, SEC-16, SEC-17; API spec sections 6.5.8 and 6.5.9.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import secrets
from datetime import timedelta
from typing import Any

from cdm.auth import AssertionInvalid, verify_assertion
from cdm.db import next_legacy_reference
from cdm.errors import ToolFailure
from cdm.masking import clean_text, contains_high_risk
from cdm.tools import Call, build_mask_context, claim_row, iso

_MARKUP = re.compile(r"[<>]")


def canonical(payload: dict[str, Any]) -> str:
    """RFC 8785-compatible for this payload shape (strings, one array, no numbers): sorted keys, no spaces."""
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def _clean_payload(call: Call, payload: dict[str, Any]) -> dict[str, Any]:
    clean = {
        "summary": clean_text(payload["summary"]).strip(),
        "coverage_indication": payload["coverage_indication"],
        "assignment": payload["assignment"],
        "next_actions": [clean_text(a).strip() for a in payload["next_actions"]],
        "package_hash": payload["package_hash"],
    }
    errs = []
    texts = [("/payload/summary", clean["summary"])] + [(f"/payload/next_actions/{i}", a) for i, a in enumerate(clean["next_actions"])]
    for path, text in texts:
        if not text:
            errs.append({"path": path, "rule": "must not be empty"})
        elif _MARKUP.search(text):
            errs.append({"path": path, "rule": "must be plain text (no markup)"})
    if errs:
        raise ToolFailure("PAYLOAD_INVALID", field_errors=errs)
    hits = [{"path": path, "rule": "contains a high-risk identifier"} for path, text in texts if contains_high_risk(text)]
    if hits:
        raise ToolFailure("PAYLOAD_CONTAINS_HIGH_RISK_IDENTIFIER", field_errors=hits)
    if clean["assignment"] not in call.settings.assignments:
        raise ToolFailure("ASSIGNMENT_NOT_ALLOWED", field_errors=[{"path": "/payload/assignment", "rule": "not in the configured assignment list"}])
    return clean


def _receipt(call: Call, key: str) -> dict[str, Any] | None:
    row = call.conn.execute("SELECT receipt FROM writeback_receipts WHERE idempotency_key = ?", (key,)).fetchone()
    return json.loads(row[0]) if row else None


def _numbered(actions: list[str] | None) -> str | None:
    return "\n".join(f"{i}. {a}" for i, a in enumerate(actions, 1)) if actions else None


def prepare_writeback(call: Call, args: dict[str, Any]) -> dict[str, Any]:
    try:
        approver = verify_assertion(args["approver_assertion"], call.settings)
    except AssertionInvalid as exc:
        raise ToolFailure("APPROVER_ASSERTION_INVALID", detail=exc.reason) from None
    call.audit["approver_sub"] = approver.sub
    payload = _clean_payload(call, args["payload"])
    number, version = args["claim_number"], args["package_version"]
    key = f"{number}:{version}"
    call.audit["claim_number"] = number
    if (receipt := _receipt(call, key)) is not None:
        raise ToolFailure("ALREADY_COMMITTED", receipt={k: receipt[k] for k in ("idempotency_key", "legacy_reference", "committed_at")})
    claim = claim_row(call, number)
    if claim["status"] == "closed":
        raise ToolFailure("CLAIM_STATE_CONFLICT", detail="claim_closed")
    ctx = build_mask_context(call, claim)
    body = canonical(payload)
    payload_hash = sha256(body)
    revoked = call.conn.execute(
        "UPDATE writeback_tokens SET state = 'revoked' WHERE claim_number = ? AND package_version = ? AND state = 'issued'",
        (number, version),
    ).rowcount
    token = "cwt_" + base64.urlsafe_b64encode(secrets.token_bytes(32)).rstrip(b"=").decode()
    token_hash = sha256(token)
    now = call.now
    expires = now + timedelta(seconds=call.settings.token_ttl_s)
    call.conn.execute(
        "INSERT INTO writeback_tokens (token_sha256, client_id, approver_sub, claim_number, package_version, payload_sha256, "
        "legacy_record_version, payload, state, issued_at, expires_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, 'issued', ?, ?)",
        (token_hash, call.caller, approver.sub, number, version, payload_hash, claim["version"], body, iso(now), iso(expires)),
    )
    call.audit["token_hash_prefix"] = token_hash[:8]
    call.audit["detail"] = f"revoked={revoked}"
    current_actions = json.loads(claim["next_actions"]) if claim["next_actions"] else None
    preview = [
        {"field": "triage_summary", "current": ctx.mask(claim["triage_summary"]), "proposed": payload["summary"]},
        {"field": "coverage_indication", "current": claim["coverage_indication"], "proposed": payload["coverage_indication"]},
        {"field": "assignment", "current": claim["assignment"], "proposed": payload["assignment"]},
        {"field": "next_actions", "current": ctx.mask(_numbered(current_actions)), "proposed": _numbered(payload["next_actions"])},
    ]
    return {"approval_token": token, "token_expires_at": iso(expires), "claim_number": number, "package_version": version,
            "idempotency_key": key, "payload_sha256": payload_hash, "legacy_record_version": claim["version"],
            "preview": preview, "revoked_tokens": revoked}


def _refuse(call: Call, reason: str, token_hash: str | None = None, state: str | None = None) -> ToolFailure:
    if token_hash and state:
        call.conn.execute("UPDATE writeback_tokens SET state = ?, refuse_reason = ? WHERE token_sha256 = ?", (state, reason, token_hash))
    call.audit["detail"] = reason
    return ToolFailure("WRITEBACK_REFUSED", detail=reason)


async def commit_writeback(call: Call, args: dict[str, Any]) -> dict[str, Any]:
    token_hash = sha256(args["approval_token"])
    call.audit["token_hash_prefix"] = token_hash[:8]
    # 1. approver assertion
    try:
        approver = verify_assertion(args["approver_assertion"], call.settings)
    except AssertionInvalid:
        raise _refuse(call, "assertion_invalid") from None
    call.audit["approver_sub"] = approver.sub
    # 2. lookup
    tok = call.conn.execute("SELECT * FROM writeback_tokens WHERE token_sha256 = ?", (token_hash,)).fetchone()
    if tok is None:
        raise _refuse(call, "unknown_token")
    call.audit["claim_number"] = tok["claim_number"]
    # 3. idempotent replay of a committed token by the same caller and approver
    if tok["state"] == "committed" and tok["client_id"] == call.caller and tok["approver_sub"] == approver.sub:
        call.audit["detail"] = "replayed"
        return {**json.loads(tok["receipt"]), "replayed": True}
    # 4. atomic consume
    now = iso(call.now)
    consumed = call.conn.execute(
        "UPDATE writeback_tokens SET state = 'in_progress' WHERE token_sha256 = ? AND state = 'issued' AND expires_at > ?",
        (token_hash, now),
    ).rowcount
    if consumed != 1:
        if tok["state"] == "issued":  # not consumed because it has expired
            raise _refuse(call, "expired", token_hash, "expired")
        raise _refuse(call, {"committed": "used", "in_progress": "in_progress"}.get(tok["state"], tok["state"]))
    # 5. bindings
    if tok["client_id"] != call.caller:
        raise _refuse(call, "caller_mismatch", token_hash, "refused")
    if tok["approver_sub"] != approver.sub:
        raise _refuse(call, "approver_mismatch", token_hash, "refused")
    if sha256(tok["payload"]) != tok["payload_sha256"]:
        raise _refuse(call, "payload_tampered", token_hash, "refused")
    number, version = tok["claim_number"], tok["package_version"]
    key = f"{number}:{version}"
    # 6. already written under this idempotency key
    if (receipt := _receipt(call, key)) is not None:
        call.conn.execute("UPDATE writeback_tokens SET state = 'committed', receipt = ? WHERE token_sha256 = ?", (json.dumps(receipt), token_hash))
        call.audit["detail"] = "replayed_by_key"
        return {**receipt, "replayed": True}
    # 7. legacy record unchanged since prepare
    claim = claim_row(call, number)
    if claim["version"] != tok["legacy_record_version"]:
        raise _refuse(call, "legacy_changed", token_hash, "refused")
    # 8. write the stored payload: conditional update on the bound version, 3 attempts with backoff
    payload = json.loads(tok["payload"])
    for attempt, backoff in enumerate(call.settings.write_backoff_s):
        failing = int(call.settings.faults.get("write_fail", 0) or 0)
        if failing > 0:
            call.settings.faults["write_fail"] = failing - 1
            if attempt < len(call.settings.write_backoff_s) - 1:
                await call.settings.sleep(backoff)
            continue
        updated = call.conn.execute(
            "UPDATE claims SET triage_summary = ?, coverage_indication = ?, assignment = ?, next_actions = ?, "
            "version = version + 1 WHERE claim_number = ? AND version = ?",
            (payload["summary"], payload["coverage_indication"], payload["assignment"], json.dumps(payload["next_actions"]),
             number, tok["legacy_record_version"]),
        ).rowcount
        if updated != 1:
            raise _refuse(call, "legacy_changed", token_hash, "refused")
        ref = next_legacy_reference(call.conn)
        receipt = {"result": "committed", "claim_number": number, "package_version": version, "idempotency_key": key,
                   "legacy_reference": ref, "committed_at": now, "legacy_record_version_after": tok["legacy_record_version"] + 1}
        call.conn.execute("INSERT INTO writeback_receipts (idempotency_key, receipt) VALUES (?, ?)", (key, json.dumps(receipt)))
        call.conn.execute("UPDATE writeback_tokens SET state = 'committed', receipt = ? WHERE token_sha256 = ?", (json.dumps(receipt), token_hash))
        call.audit["legacy_reference"] = ref
        call.audit["detail"] = f"attempt={attempt + 1}"
        return {**receipt, "replayed": False}
    call.conn.execute("UPDATE writeback_tokens SET state = 'write_failed' WHERE token_sha256 = ?", (token_hash,))
    call.audit["detail"] = "write_failed"
    raise ToolFailure("WRITE_FAILED", detail="write_failed")
