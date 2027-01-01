"""SEC-05 approver assertion, SEC-16 prepare, SEC-17 approval token (MT-17 in the implementation plan).

Covers: T-024, T-025, T-026, T-027, T-034.
"""

from __future__ import annotations

import asyncio
import json
from datetime import timedelta
from pathlib import Path

import pytest
from mcp import Client

from cdm.auth import mint_assertion
from tests.conftest import APPROVER_KEY, CALLER_KEY, NOW, assertion

CLAIM = "CLM-2027-000101"
PAYLOAD = {"summary": "Water damage at the insured warehouse; coverage depends on the maintenance exclusion.",
           "coverage_indication": "possible_exclusion", "assignment": "FIELD_ADJUSTER",
           "next_actions": ["Request the roof maintenance contract.", "Schedule a field inspection within 5 business days."],
           "package_hash": "a" * 64}


async def prepare(call, **over):
    args = {"claim_number": CLAIM, "package_version": 2, "payload": PAYLOAD, "approver_assertion": assertion(), **over}
    return await call("review-approval", "prepare_writeback", args)


async def commit(call, token, sub="adj.kim"):
    return await call("review-approval", "commit_writeback", {"approval_token": token, "approver_assertion": assertion(sub)})


def claim(db):
    return db.execute("SELECT * FROM claims WHERE claim_number = ?", (CLAIM,)).fetchone()


def last_audit(db):
    return db.execute("SELECT * FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()


async def test_prepare_then_commit_writes_exactly_the_previewed_payload(call, db):
    is_error, prep = await prepare(call)
    assert not is_error, prep
    assert prep["approval_token"].startswith("cwt_") and len(prep["approval_token"]) == 47
    assert prep["legacy_record_version"] == 7 and prep["idempotency_key"] == f"{CLAIM}:2"
    preview = {p["field"]: p for p in prep["preview"]}
    assert preview["assignment"] == {"field": "assignment", "current": "UNASSIGNED", "proposed": "FIELD_ADJUSTER"}
    assert preview["triage_summary"]["proposed"] == PAYLOAD["summary"]
    is_error, receipt = await commit(call, prep["approval_token"])
    assert not is_error, receipt
    assert receipt["result"] == "committed" and not receipt["replayed"] and receipt["legacy_record_version_after"] == 8
    row = claim(db)
    assert (row["triage_summary"], row["assignment"], row["version"]) == (PAYLOAD["summary"], "FIELD_ADJUSTER", 8)
    assert json.loads(row["next_actions"]) == PAYLOAD["next_actions"]
    assert last_audit(db)["approver_sub"] == "adj.kim"


async def test_only_the_token_hash_is_stored(call, settings):
    _, prep = await prepare(call)
    assert prep["approval_token"].encode() not in Path(settings.db_path).read_bytes()


async def test_replay_after_commit_returns_the_original_receipt(call, db):
    _, prep = await prepare(call)
    _, first = await commit(call, prep["approval_token"])
    is_error, again = await commit(call, prep["approval_token"])
    assert not is_error and again["replayed"] and again["legacy_reference"] == first["legacy_reference"]
    assert claim(db)["version"] == 8


async def test_replay_by_another_approver_is_refused(call):
    _, prep = await prepare(call)
    await commit(call, prep["approval_token"])
    is_error, body = await commit(call, prep["approval_token"], sub="adj.other")
    assert is_error and body["error"]["code"] == "WRITEBACK_REFUSED"


async def test_expired_token_is_refused(call, clock, db):
    _, prep = await prepare(call)
    clock.now = NOW + timedelta(minutes=16)
    is_error, body = await call("review-approval", "commit_writeback", {
        "approval_token": prep["approval_token"],
        "approver_assertion": mint_assertion(APPROVER_KEY, "adj.kim", now=int(clock.now.timestamp()))})
    assert is_error and body["error"]["code"] == "WRITEBACK_REFUSED"
    assert last_audit(db)["detail"] == "expired" and claim(db)["version"] == 7


async def test_wrong_approver_is_refused(call, db):
    _, prep = await prepare(call)
    is_error, body = await commit(call, prep["approval_token"], sub="adj.mallory")
    assert is_error and body["error"]["code"] == "WRITEBACK_REFUSED"
    assert last_audit(db)["detail"] == "approver_mismatch" and claim(db)["version"] == 7
    is_error, _ = await commit(call, prep["approval_token"])  # a refused token is spent
    assert is_error


async def test_wrong_caller_binding_is_refused(call, db):
    _, prep = await prepare(call)
    db.execute("UPDATE writeback_tokens SET client_id = 'triage-graph'")
    is_error, body = await commit(call, prep["approval_token"])
    assert is_error and last_audit(db)["detail"] == "caller_mismatch"


async def test_tampered_stored_payload_is_refused(call, db):
    _, prep = await prepare(call)
    db.execute("UPDATE writeback_tokens SET payload = replace(payload, 'FIELD_ADJUSTER', 'LARGE_LOSS_UNIT')")
    is_error, body = await commit(call, prep["approval_token"])
    assert is_error and last_audit(db)["detail"] == "payload_tampered" and claim(db)["assignment"] == "UNASSIGNED"


async def test_legacy_change_between_prepare_and_commit_is_refused(call, db):
    _, prep = await prepare(call)
    await call("triage-graph", "route_to_manual_queue", {"claim_number": CLAIM, "run_id": "run_racecheck", "reason_code": "STEP_CAP"})
    is_error, body = await commit(call, prep["approval_token"])
    assert is_error and last_audit(db)["detail"] == "legacy_changed" and claim(db)["triage_summary"] is None


async def test_a_new_prepare_revokes_the_earlier_token(call):
    _, first = await prepare(call)
    _, second = await prepare(call)
    assert second["revoked_tokens"] == 1
    assert (await commit(call, first["approval_token"]))[0] is True
    assert (await commit(call, second["approval_token"]))[0] is False


async def test_concurrent_double_commit_writes_once(servers, db):
    server = servers("review-approval")
    async with Client(server) as c:
        prep = (await c.call_tool("prepare_writeback", {"claim_number": CLAIM, "package_version": 2, "payload": PAYLOAD,
                                                        "approver_assertion": assertion()})).structured_content
        args = {"approval_token": prep["approval_token"], "approver_assertion": assertion()}
        results = await asyncio.gather(c.call_tool("commit_writeback", args), c.call_tool("commit_writeback", args))
    bodies = [r.structured_content for r in results]
    assert sorted(b.get("replayed") for b in bodies) == [False, True]
    assert claim(db)["version"] == 8
    assert db.execute("SELECT COUNT(*) FROM writeback_receipts").fetchone()[0] == 1


async def test_transient_write_failures_are_retried_with_backoff(call, settings, sleeps, db):
    _, prep = await prepare(call)
    settings.faults["write_fail"] = 2
    is_error, receipt = await commit(call, prep["approval_token"])
    assert not is_error and sleeps == [1.0, 4.0] and claim(db)["version"] == 8


async def test_three_failed_writes_give_write_failed_and_write_nothing(call, settings, db):
    _, prep = await prepare(call)
    settings.faults["write_fail"] = 3
    is_error, body = await commit(call, prep["approval_token"])
    assert is_error and body["error"]["code"] == "WRITE_FAILED" and claim(db)["version"] == 7
    assert db.execute("SELECT state FROM writeback_tokens").fetchone()[0] == "write_failed"


async def test_prepare_after_commit_returns_already_committed(call):
    _, prep = await prepare(call)
    await commit(call, prep["approval_token"])
    is_error, body = await prepare(call)
    assert is_error and body["error"]["code"] == "ALREADY_COMMITTED" and body["error"]["receipt"]["idempotency_key"] == f"{CLAIM}:2"


@pytest.mark.parametrize(("payload", "code"), [
    ({**PAYLOAD, "send_letter": True}, "PAYLOAD_INVALID"),
    ({**PAYLOAD, "summary": "<script>alert(1)</script>"}, "PAYLOAD_INVALID"),
    ({**PAYLOAD, "summary": "x" * 4001}, "PAYLOAD_INVALID"),
    ({**PAYLOAD, "next_actions": ["Call the claimant; SSN 987-65-4321"]}, "PAYLOAD_CONTAINS_HIGH_RISK_IDENTIFIER"),
    ({**PAYLOAD, "summary": "Pay to account 000123456789"}, "PAYLOAD_CONTAINS_HIGH_RISK_IDENTIFIER"),
    ({**PAYLOAD, "assignment": "CEO_OFFICE"}, "ASSIGNMENT_NOT_ALLOWED"),
    ({**PAYLOAD, "coverage_indication": "denied"}, "PAYLOAD_INVALID"),
])
async def test_bad_payloads_are_rejected(call, db, payload, code):
    is_error, body = await prepare(call, payload=payload)
    assert is_error and body["error"]["code"] == code
    assert "987-65-4321" not in json.dumps(body) and "000123456789" not in json.dumps(body)
    assert db.execute("SELECT COUNT(*) FROM writeback_tokens").fetchone()[0] == 0


@pytest.mark.parametrize("bad", [
    mint_assertion(APPROVER_KEY, "adj.kim", now=int(NOW.timestamp()) - 600),                      # expired
    mint_assertion(APPROVER_KEY, "adj.kim", now=int(NOW.timestamp()), audience="other-service"),  # wrong audience
    mint_assertion(APPROVER_KEY, "adj.kim", now=int(NOW.timestamp()), roles=["viewer"]),          # no approving role
    mint_assertion(APPROVER_KEY, "adj.kim", now=int(NOW.timestamp()), lifetime=3600),             # lifetime > 300 s
    mint_assertion(CALLER_KEY, "adj.kim", now=int(NOW.timestamp())),                              # wrong signing key
])
async def test_invalid_approver_assertions_are_rejected(call, bad):
    is_error, body = await prepare(call, approver_assertion=bad)
    assert is_error and body["error"]["code"] == "APPROVER_ASSERTION_INVALID"


async def test_closed_claim_cannot_be_prepared(call):
    is_error, body = await prepare(call, claim_number="CLM-2027-000105")
    assert is_error and body["error"]["code"] == "CLAIM_STATE_CONFLICT"
