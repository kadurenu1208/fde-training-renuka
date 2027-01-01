"""SEC-06 exactly nine tools, SEC-08 per-caller allow-list, SEC-09 argument validation, output schemas.

Covers: T-013, T-014, T-033.
"""

from __future__ import annotations

import json

import pytest
from jsonschema import Draft202012Validator
from mcp import Client

from cdm import contract
from cdm.settings import CALLERS
from tests.conftest import assertion

NINE = {"list_new_claims", "get_claim", "list_documents", "get_document_text", "get_prior_claims", "get_claim_dates",
        "route_to_manual_queue", "prepare_writeback", "commit_writeback"}
ALLOW = {  # API spec 6.1 per-caller allow-list
    "intake": {"list_new_claims"},
    "triage-graph": {"get_claim", "list_documents", "get_document_text", "get_prior_claims", "route_to_manual_queue"},
    "review-approval": {"prepare_writeback", "commit_writeback"},
    "jobs": {"list_new_claims", "get_claim_dates", "route_to_manual_queue"},
}
VALID_ARGS = {
    "list_new_claims": {"since": "2026-12-30T00:00:00Z"},
    "get_claim": {"claim_number": "CLM-2027-000101", "view": "routing"},
    "list_documents": {"claim_number": "CLM-2027-000101"},
    "get_document_text": {"claim_number": "CLM-2027-000101", "document_id": "DOC-00000411", "page_from": 1, "page_to": 1},
    "get_prior_claims": {"claim_number": "CLM-2027-000101"},
    "get_claim_dates": {"claim_numbers": ["CLM-2027-000101"]},
    "route_to_manual_queue": {"claim_number": "CLM-2027-000102", "run_id": "run_matrix01", "reason_code": "STEP_CAP"},
    "prepare_writeback": None,  # needs an assertion; built in the test
    "commit_writeback": {"approval_token": "cwt_" + "A" * 43, "approver_assertion": "a.b.c"},
}


async def listed(servers, caller):
    async with Client(servers(caller)) as c:
        return {t.name: t for t in (await c.list_tools()).tools}


async def test_the_four_callers_together_see_exactly_nine_tools(servers):
    union = set()
    for caller in CALLERS:
        union |= set(await listed(servers, caller))
    assert union == NINE
    banned = ("pay", "deny", "delete", "reveal", "debug", "admin", "raw")
    assert not [n for n in union if any(b in n for b in banned)]


@pytest.mark.parametrize("caller", CALLERS)
async def test_tools_list_returns_only_the_callers_tools(servers, caller):
    assert set(await listed(servers, caller)) == ALLOW[caller]


@pytest.mark.parametrize("caller", CALLERS)
@pytest.mark.parametrize("tool", sorted(NINE))
async def test_allow_list_matrix(call, servers, db, caller, tool):
    args = VALID_ARGS[tool] or {"claim_number": "CLM-2027-000101", "package_version": 1, "approver_assertion": assertion(),
                                "payload": {"summary": "s", "coverage_indication": "cannot_determine", "assignment": "DESK_ADJUSTER",
                                            "next_actions": [], "package_hash": "0" * 64}}
    before = servers(caller).forbidden_calls[(caller, tool)]
    is_error, body = await call(caller, tool, args)
    code = body.get("error", {}).get("code")
    if tool in ALLOW[caller]:
        assert code != "FORBIDDEN"
    else:
        assert is_error and code == "FORBIDDEN"
        assert servers(caller).forbidden_calls[(caller, tool)] == before + 1
        row = db.execute("SELECT result_code, client_id, tool FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
        assert tuple(row) == ("FORBIDDEN", caller, tool)


async def test_unknown_tool_is_forbidden(call):
    is_error, body = await call("triage-graph", "reveal_ssn", {"claim_number": "CLM-2027-000101"})
    assert is_error and body["error"]["code"] == "FORBIDDEN"


async def test_annotations_follow_the_contract(servers):
    tools = {}
    for caller in CALLERS:
        tools |= await listed(servers, caller)
    for name, t in tools.items():
        spec = contract.BY_NAME[name]
        a = t.annotations
        assert (a.read_only_hint, a.destructive_hint, a.idempotent_hint, a.open_world_hint) == (spec.read_only, spec.destructive, spec.idempotent, False)
        assert t.input_schema["additionalProperties"] is False


INJECTIONS = ["' OR 1=1--", "CLM-2027-000101'; DROP TABLE claims;--", "../../etc/passwd", "987-65-4321", "A" * 5000]


@pytest.mark.parametrize("bad", INJECTIONS)
async def test_malformed_arguments_are_rejected_without_echo(call, db, bad):
    before = db.execute("SELECT COUNT(*) FROM claims").fetchone()[0]
    is_error, body = await call("triage-graph", "get_claim", {"claim_number": bad, "view": "full"})
    assert is_error and body["error"]["code"] == "VALIDATION_ERROR"
    assert body["error"]["field_errors"][0]["path"] == "/claim_number"
    assert bad not in json.dumps(body) and "4321" not in json.dumps(body)
    assert db.execute("SELECT COUNT(*) FROM claims").fetchone()[0] == before


async def test_extra_properties_are_rejected(call):
    is_error, body = await call("triage-graph", "get_claim", {"claim_number": "CLM-2027-000101", "view": "full", "debug": True})
    assert is_error and body["error"]["code"] == "VALIDATION_ERROR"


async def test_document_of_another_claim_is_not_found(call):
    is_error, body = await call("triage-graph", "get_document_text",
                                {"claim_number": "CLM-2027-000102", "document_id": "DOC-00000411", "page_from": 1, "page_to": 1})
    assert is_error and body["error"]["code"] == "DOCUMENT_NOT_FOUND"


@pytest.mark.parametrize("since", ["2026-12-20T00:00:00Z", "2027-01-05T00:00:00Z", "yesterday"])
async def test_since_must_be_recent_and_not_future(call, since):
    is_error, body = await call("intake", "list_new_claims", {"since": since})
    assert is_error and body["error"]["code"] == "VALIDATION_ERROR"


async def test_page_range_rules(call):
    base = {"claim_number": "CLM-2027-000101", "document_id": "DOC-00000411"}
    for p_from, p_to in [(2, 1), (3, 3), (1, 60)]:
        is_error, body = await call("triage-graph", "get_document_text", {**base, "page_from": p_from, "page_to": p_to})
        assert is_error and body["error"]["code"] == "VALIDATION_ERROR", (p_from, p_to)


SEEDED_CLAIMS = ["CLM-2027-000101", "CLM-2027-000102", "CLM-2027-000103", "CLM-2027-000104", "CLM-2027-000106"]


async def test_read_outputs_validate_against_their_schemas(call):
    checks = [("intake", "list_new_claims", {"since": "2026-12-27T00:00:00Z"}),
              ("jobs", "get_claim_dates", {"claim_numbers": [*SEEDED_CLAIMS, "CLM-2099-000001"]})]
    for n in SEEDED_CLAIMS:
        checks += [("triage-graph", "get_claim", {"claim_number": n, "view": v}) for v in ("routing", "full")]
        checks += [("triage-graph", "list_documents", {"claim_number": n}), ("triage-graph", "get_prior_claims", {"claim_number": n})]
    checks += [("triage-graph", "get_document_text", {"claim_number": c, "document_id": d, "page_from": 1, "page_to": 2})
               for c, d in [("CLM-2027-000101", "DOC-00000411"), ("CLM-2027-000102", "DOC-00000501"), ("CLM-2027-000103", "DOC-00000604")]]
    for caller, tool, args in checks:
        is_error, body = await call(caller, tool, args)
        assert not is_error, (tool, args, body)
        errors = list(Draft202012Validator(contract.schema(f"{tool}.output")).iter_errors(body))
        assert not errors, (tool, args, [e.message for e in errors])


async def test_error_bodies_validate_against_the_error_schema(call):
    _, body = await call("triage-graph", "get_claim", {"claim_number": "CLM-2099-000001", "view": "full"})
    assert body["error"]["code"] == "CLAIM_NOT_FOUND"
    assert not list(Draft202012Validator(contract.schema("error")).iter_errors(body))


async def test_list_new_claims_pages_with_a_cursor(call):
    _, first = await call("intake", "list_new_claims", {"since": "2026-12-27T00:00:00Z", "limit": 2})
    assert len(first["claims"]) == 2 and first["next_cursor"]
    _, second = await call("intake", "list_new_claims", {"since": "2026-12-27T00:00:00Z", "limit": 2, "cursor": first["next_cursor"]})
    assert {c["claim_number"] for c in first["claims"]}.isdisjoint(c["claim_number"] for c in second["claims"])
