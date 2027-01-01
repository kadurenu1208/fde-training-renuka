"""SEC-12 field allow-lists, SEC-18 manual queue, SEC-19 audit, SEC-20 limits, SEC-21 secrets, SEC-24 fixtures.

Covers: T-009, T-010, T-019, T-021, T-023, T-028, T-029, T-034.
"""

from __future__ import annotations

import io
import json
import re
from pathlib import Path

import pytest

from cdm.server import create_server
from tests.conftest import APPROVER_KEY, CALLER_KEY, SEEDED_RAW, leaks

ROUTE = {"claim_number": "CLM-2027-000102", "run_id": "run_ops00001", "reason_code": "COST_CAP", "note": "Cost cap hit; claimant SSN 987-65-4321 in file."}


async def test_unknown_and_protected_columns_never_leave_the_server(call, db):
    db.execute("ALTER TABLE claims ADD COLUMN surprise_column TEXT")
    db.execute("UPDATE claims SET surprise_column = 'SURPRISE', religion = 'SYNTHETIC-PROTECTED'")
    for view in ("full", "routing"):
        _, body = await call("triage-graph", "get_claim", {"claim_number": "CLM-2027-000101", "view": view})
        text = json.dumps(body)
        for s in ("SURPRISE", "SYNTHETIC-PROTECTED", "LEGACY-INTERNAL-FIELD", "1970-01-01", "race", "gender", "date_of_birth"):
            assert s not in text, (view, s)


async def test_prior_claims_are_summaries_only(call):
    _, body = await call("triage-graph", "get_prior_claims", {"claim_number": "CLM-2027-000101"})
    assert {c["claim_number"] for c in body["prior_claims"]} == {"CLM-2027-000105", "CLM-2026-000077"}
    assert body["count_same_policy_12m"] == 2
    assert {c["paid_band"] for c in body["prior_claims"]} == {"UNDER_10K", "10K_TO_50K"}
    assert "Slip and fall" not in json.dumps(body)


async def test_route_changes_only_the_queue_and_is_idempotent(call, db):
    before = dict(db.execute("SELECT * FROM claims WHERE claim_number = ?", (ROUTE["claim_number"],)).fetchone())
    is_error, first = await call("triage-graph", "route_to_manual_queue", ROUTE)
    assert not is_error and first["result"] == "routed"
    after = dict(db.execute("SELECT * FROM claims WHERE claim_number = ?", (ROUTE["claim_number"],)).fetchone())
    changed = {k for k in before if before[k] != after[k]}
    assert changed == {"queue", "version"} and after["queue"] == "MANUAL_TRIAGE"
    _, again = await call("triage-graph", "route_to_manual_queue", ROUTE)
    assert again["result"] == "already_routed" and again["routed_at"] == first["routed_at"]
    note = db.execute("SELECT note FROM manual_queue_events").fetchone()[0]
    assert "[SSN_1]" in note and "4321" not in note


async def test_route_for_claim_already_in_manual_queue(call):
    _, body = await call("jobs", "route_to_manual_queue", {"claim_number": "CLM-2027-000106", "run_id": "dlq_msg-0001", "reason_code": "DLQ"})
    assert body["result"] == "already_routed"


async def test_route_rejects_unknown_reason_and_closed_claims(call):
    is_error, body = await call("triage-graph", "route_to_manual_queue", {**ROUTE, "reason_code": "BECAUSE"})
    assert body["error"]["code"] == "VALIDATION_ERROR"
    is_error, body = await call("triage-graph", "route_to_manual_queue", {**ROUTE, "claim_number": "CLM-2027-000105"})
    assert body["error"]["code"] == "CLAIM_STATE_CONFLICT"


async def test_every_call_writes_one_audit_row_without_raw_values(call, db):
    n0 = db.execute("SELECT COUNT(*) FROM audit_log").fetchone()[0]
    await call("triage-graph", "get_claim", {"claim_number": "CLM-2027-000102", "view": "full"})
    await call("triage-graph", "route_to_manual_queue", ROUTE)
    await call("intake", "get_claim", {"claim_number": "CLM-2027-000102", "view": "full"})
    await call("triage-graph", "get_claim", {"claim_number": "987-65-4321", "view": "full"})
    rows = [dict(r) for r in db.execute("SELECT * FROM audit_log WHERE seq > ?", (n0,))]
    assert [r["result_code"] for r in rows] == ["OK", "OK", "FORBIDDEN", "VALIDATION_ERROR"]
    assert json.loads(rows[0]["masks_applied"]) == {"SSN": 2, "TIN": 1}  # description + claimant SSN, insured TIN
    assert not leaks(rows, SEEDED_RAW)


async def test_audit_log_is_append_only(call, db):
    await call("intake", "list_new_claims", {"since": "2026-12-30T00:00:00Z"})
    for sql in ("UPDATE audit_log SET result_code = 'OK'", "DELETE FROM audit_log"):
        with pytest.raises(Exception, match="append-only"):
            db.execute(sql)


async def test_calls_fail_and_have_no_effect_when_audit_is_unavailable(call, settings, db):
    settings.faults["audit_down"] = True
    is_error, body = await call("triage-graph", "route_to_manual_queue", ROUTE)
    assert is_error and body["error"]["code"] == "AUDIT_UNAVAILABLE" and body["error"]["retryable"]
    assert db.execute("SELECT queue FROM claims WHERE claim_number = ?", (ROUTE["claim_number"],)).fetchone()[0] == "AI_TRIAGE"
    assert db.execute("SELECT COUNT(*) FROM manual_queue_events").fetchone()[0] == 0


async def test_rate_limit_per_caller(call, settings):
    settings.rate_limit_default = 3
    results = [await call("intake", "list_new_claims", {"since": "2026-12-30T00:00:00Z"}) for _ in range(4)]
    assert [r[0] for r in results] == [False, False, False, True]
    err = results[-1][1]["error"]
    assert err["code"] == "RATE_LIMITED" and err["retryable"] and err["retry_after_seconds"] >= 1


async def test_legacy_outage_is_retryable(call, settings):
    settings.faults["legacy_down"] = True
    _, body = await call("triage-graph", "get_claim", {"claim_number": "CLM-2027-000101", "view": "full"})
    assert body["error"]["code"] == "LEGACY_UNAVAILABLE" and body["error"]["retryable"]


async def test_withheld_documents(call):
    _, docs = await call("triage-graph", "list_documents", {"claim_number": "CLM-2027-000103"})
    avail = {d["document_id"]: d["availability"] for d in docs["documents"]}
    assert avail == {"DOC-00000601": "withheld_card_data", "DOC-00000602": "withheld_oversized",
                     "DOC-00000603": "withheld_unsupported_type", "DOC-00000604": "available"}
    for doc in ("DOC-00000601", "DOC-00000602", "DOC-00000603"):
        is_error, body = await call("triage-graph", "get_document_text",
                                    {"claim_number": "CLM-2027-000103", "document_id": doc, "page_from": 1, "page_to": 1})
        assert body["error"]["code"] == "DOCUMENT_WITHHELD"


async def test_document_text_is_an_untrusted_escaped_envelope(call):
    _, body = await call("triage-graph", "get_document_text",
                         {"claim_number": "CLM-2027-000102", "document_id": "DOC-00000501", "page_from": 1, "page_to": 1})
    page = body["pages"][0]
    assert (page["source"], page["trust"], page["masked"]) == ("claim_document", "untrusted", True)
    assert "</document>" not in page["text"] and "&lt;/document&gt;" in page["text"]
    assert not re.search("[\u200b\u202e\u202c]", page["text"])


async def test_secrets_never_appear_in_output_or_logs(settings, call, caplog):
    stream = io.StringIO()
    server = create_server(settings, fixed_caller="review-approval")
    server.audit.stream = stream
    from mcp import Client

    from tests.conftest import assertion
    async with Client(server) as c:
        r = await c.call_tool("prepare_writeback", {"claim_number": "CLM-2027-000101", "package_version": 1, "approver_assertion": assertion(),
                                                    "payload": {"summary": "s", "coverage_indication": "cannot_determine",
                                                                "assignment": "DESK_ADJUSTER", "next_actions": [], "package_hash": "0" * 64}})
    everything = stream.getvalue() + caplog.text + json.dumps(r.structured_content) + Path(settings.db_path).read_bytes().decode("latin-1")
    server.conn.close()
    for secret in (CALLER_KEY, APPROVER_KEY):
        assert secret.decode() not in everything


def test_database_file_is_owner_only(settings, servers):
    servers("jobs")
    assert Path(settings.db_path).stat().st_mode & 0o777 == 0o600


# -- SEC-24: fixtures are synthetic -------------------------------------------------------------------------

PUBLISHED_TEST_PANS = {"4111111111111111", "4012888888881881", "5555555555554444", "5105105105105100", "378282246310005",
                       "371449635398431", "6011111111111117", "3530111333300000", "4222222222222"}


def _fixture_strings() -> list[str]:
    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                yield from walk(x)
        elif isinstance(v, list):
            for x in v:
                yield from walk(x)
        elif isinstance(v, str):
            yield v
    from tests import masking_corpus
    seed = json.loads((Path(__file__).parent.parent / "data" / "seed.json").read_text())
    corpus = [t for t, _, _ in masking_corpus.positives()] + masking_corpus.negatives()
    return list(walk(seed)) + corpus


def test_fixtures_use_only_synthetic_identifier_ranges():
    bad = []
    for s in _fixture_strings():
        t = s.translate(str.maketrans("０１２３４５６７８９－", "0123456789-")).replace("\u200b", "")
        t = re.sub(r"[A-Z]{2}[0-9]{2}(?: ?[A-Z0-9]){11,30}", " ", t)  # synthetic IBANs (EXMP bank code) are checked by mod-97 elsewhere
        t = re.sub(r"(?<![0-9])[0-9]{5}-[0-9]{4}(?![0-9])", " ", t)  # ZIP+4
        for m in re.finditer(r"(?<![0-9])([0-9]{3})[- .]{0,2}\n?([0-9]{2})[- .]{0,2}\n?([0-9]{4})(?![0-9]|\.[0-9])", t):
            v = "".join(m.groups())
            if not (v.startswith("98765432") or v.startswith("9") or v.startswith("0")):  # SSA range, 9xx ITIN/TIN, ABA test
                bad.append((s, m.group()))
        for m in re.finditer(r"(?<![0-9])([0-9]{2})-([0-9]{7})(?![0-9])", t):
            if not m.group(1).startswith("9"):
                bad.append((s, m.group()))
        for m in re.finditer(r"(?<![0-9])(?:[0-9][ -]?){12,18}[0-9](?![0-9])", t):
            digits = re.sub(r"[^0-9]", "", m.group())
            if 13 <= len(digits) <= 19 and digits not in PUBLISHED_TEST_PANS and not digits.startswith("000"):
                bad.append((s, m.group()))
    assert not bad, bad[:10]
