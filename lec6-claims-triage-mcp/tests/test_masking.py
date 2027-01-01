"""SEC-10 fail closed, SEC-11 rules, SEC-13 one-way, SEC-14 release gate (corpus + property test).

Covers: T-017, T-018, T-033.
"""

from __future__ import annotations

import random
import re

import pytest

from cdm.masking import MaskContext
from cdm.settings import CALLERS
from tests.conftest import SEEDED_RAW, leaks
from tests.masking_corpus import negatives, positives, random_identifier

pytestmark = pytest.mark.masking


def test_positive_corpus_is_large_enough_and_fully_masked():
    cases = positives()
    assert len(cases) >= 200
    failures = []
    for text, raw, category in cases:
        ctx = MaskContext()
        out = ctx.mask(text)
        if leaks(out, [raw]) or not re.search(r"\[(SSN|TIN|BANK_ACCT|ROUTING|CARD)_[0-9]+\]", out or ""):
            failures.append((text, out))
    assert not failures, failures[:10]


def test_positive_corpus_categories():
    wrong = []
    for text, _raw, category in positives():
        out = MaskContext().mask(text)
        if f"[{category}_" not in out:
            wrong.append((text, out, category))
    # Over-masking may pick a neighbouring category for an unlabelled value; labelled values must be right.
    assert len(wrong) <= len(positives()) * 0.05, wrong[:10]


def test_negative_corpus_is_preserved():
    cases = negatives()
    assert len(cases) >= 100
    changed = [(t, MaskContext().mask(t)) for t in cases if MaskContext().mask(t) != t]
    assert len(changed) <= len(cases) * 0.05, changed


def test_placeholders_are_numbered_and_carry_no_digits_of_the_value():
    ctx = MaskContext()
    out = ctx.mask("SSN 987-65-4321, FEIN 91-2345678, again 987654321")
    assert out == "SSN [SSN_1], FEIN [TIN_1], again [SSN_1]"
    assert ctx.masks_applied() == {"SSN": 2, "TIN": 1}


async def test_structured_numbering_is_consistent_across_tools(call):
    _, full = await call("triage-graph", "get_claim", {"claim_number": "CLM-2027-000101", "view": "full"})
    insured = next(p for p in full["parties"] if p["role"] == "insured")
    _, doc = await call("triage-graph", "get_document_text",
                        {"claim_number": "CLM-2027-000101", "document_id": "DOC-00000411", "page_from": 1, "page_to": 1})
    assert insured["tax_id"] == "[TIN_1]" and "FEIN [TIN_1]" in doc["pages"][0]["text"]
    _, docs = await call("triage-graph", "list_documents", {"claim_number": "CLM-2027-000101"})
    assert docs["documents"][0]["file_name"] == "notice_of_loss_FEIN_[TIN_1].pdf"


async def test_fail_closed_on_masking_error(call, settings):
    settings.faults["masking_error"] = True
    is_error, body = await call("triage-graph", "get_document_text",
                                {"claim_number": "CLM-2027-000101", "document_id": "DOC-00000412", "page_from": 1, "page_to": 1})
    assert not is_error
    page = body["pages"][0]
    assert page["text"] == "[PAGE_WITHHELD]" and page["withheld"] and page["withheld_reason"] == "masking_error"
    assert body["masking"]["masking_incomplete"] is True


async def test_low_confidence_page_is_withheld(call):
    _, body = await call("triage-graph", "get_document_text",
                         {"claim_number": "CLM-2027-000101", "document_id": "DOC-00000411", "page_from": 1, "page_to": 2})
    assert [p["withheld"] for p in body["pages"]] == [False, True]
    assert body["pages"][1]["withheld_reason"] == "low_ocr_confidence" and body["masking"]["masking_incomplete"]


ALL_CALLS = {
    "intake": [("list_new_claims", {"since": "2026-12-27T00:00:00Z"})],
    "jobs": [("list_new_claims", {"since": "2026-12-27T00:00:00Z"}),
             ("get_claim_dates", {"claim_numbers": ["CLM-2027-000101", "CLM-2027-000102", "CLM-2027-000103", "CLM-2027-000104"]})],
    "triage-graph": [(t, {"claim_number": c, **extra}) for c in ("CLM-2027-000101", "CLM-2027-000102", "CLM-2027-000103", "CLM-2027-000104")
                     for t, extra in (("get_claim", {"view": "full"}), ("get_claim", {"view": "routing"}), ("list_documents", {}), ("get_prior_claims", {}))]
    + [("get_document_text", {"claim_number": c, "document_id": d, "page_from": 1, "page_to": 2})
       for c, d in (("CLM-2027-000101", "DOC-00000411"), ("CLM-2027-000101", "DOC-00000412"), ("CLM-2027-000101", "DOC-00000413"),
                    ("CLM-2027-000102", "DOC-00000501"), ("CLM-2027-000103", "DOC-00000604"))]
    + [("get_document_text", {"claim_number": "CLM-2027-000101", "document_id": "DOC-00000412", "page_from": 1, "page_to": 1, "party_names": "role_labels"})],
}


@pytest.mark.parametrize("caller", CALLERS)
async def test_no_tool_returns_a_raw_or_partial_identifier(call, caller):
    for tool, args in ALL_CALLS.get(caller, []):
        _, body = await call(caller, tool, args)
        assert not leaks(body, SEEDED_RAW), (tool, args, leaks(body, SEEDED_RAW))


async def test_routing_view_has_no_contact_details(call):
    _, body = await call("triage-graph", "get_claim", {"claim_number": "CLM-2027-000101", "view": "routing"})
    assert "parties" not in body
    text = body["loss_description"]
    for s in ("Example Manufacturing", "Example Roofing", "@", "555-0142"):
        assert s not in text
    assert "[INSURED]" in text and "[PAYEE_1]" in text and "[EMAIL]" in text and "[PHONE]" in text


async def test_property_random_identifiers_never_leak(call, db):
    rng = random.Random(20270101)
    fillers = ["Adjuster note:", "Per the insured,", "Document says", "Vendor line reads", "See attached"]
    for i in range(200):
        text, raw = random_identifier(rng)
        blob = f"{rng.choice(fillers)} {text} end."
        target = rng.choice(["desc", "page", "file", "title"])
        db.execute("UPDATE claims SET loss_description = ? WHERE claim_number = 'CLM-2027-000101'",
                   (blob if target == "desc" else "Water damage.",))
        db.execute("UPDATE document_pages SET text = ? WHERE document_id = 'DOC-00000413'", (blob if target == "page" else "Photos.",))
        db.execute("UPDATE documents SET file_name = ?, title = ? WHERE document_id = 'DOC-00000413'",
                   (blob if target == "file" else "photo_log.txt", blob if target == "title" else "Photo log"))
        results = [await call("triage-graph", "get_claim", {"claim_number": "CLM-2027-000101", "view": v}) for v in ("full", "routing")]
        results.append(await call("triage-graph", "list_documents", {"claim_number": "CLM-2027-000101"}))
        results.append(await call("triage-graph", "get_document_text",
                                  {"claim_number": "CLM-2027-000101", "document_id": "DOC-00000413", "page_from": 1, "page_to": 1}))
        for _, body in results:
            assert not leaks(body, [raw]), (i, blob, body)
