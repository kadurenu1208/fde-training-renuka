from __future__ import annotations

import json

import pytest

from cca import scheduling_server
from cca.approvals import ApprovalError, ApprovalSigner, RequestStore
from cca.resilience import BackendUnavailable, CircuitBreaker, CircuitOpen, call_backend
from cca.write_service import WriteService
from tests.conftest import call


async def _prepare_booking(sched, slot_id="Y-201", patient_id="P001"):
    r = await call(sched, "scheduling_prepare_booking",
                   {"patient_id": patient_id, "slot_id": slot_id, "reason": "Cardiology follow-up after discharge"})
    assert not r.is_error, r.content[0].text
    return r.structured_content["request_id"]


def _approve(settings, request_id, approver="coord.alice"):
    store = RequestStore(settings)
    store.update(request_id, status="approved", approver=approver)
    return ApprovalSigner(settings).issue(store.get(request_id), approver)


async def test_find_slots_merges_three_systems_earliest_first(sched):
    r = await call(sched, "scheduling_find_slots", {"specialty": "cardiology", "within_days": 14})
    data = r.structured_content
    assert [s["slot_id"] for s in data["slots"]] == ["Y-201", "X-101", "Z-303", "X-102"]
    assert data["complete"] is True


async def test_find_slots_names_unavailable_system(make_settings):
    server = scheduling_server.create_server(make_settings(down=frozenset({"sched_z"})))
    r = await call(server, "scheduling_find_slots", {"specialty": "cardiology"})
    assert r.structured_content["unavailable_systems"] == ["sched_z"]
    assert "Z-303" not in [s["slot_id"] for s in r.structured_content["slots"]]


async def test_prepare_creates_pending_request_and_books_nothing(sched, settings):
    request_id = await _prepare_booking(sched)
    assert RequestStore(settings).get(request_id)["status"] == "pending_approval"
    assert not (settings.state_dir / "bookings.json").exists()


async def test_prepare_refuses_patient_off_panel(sched):
    r = await call(sched, "scheduling_prepare_booking",
                   {"patient_id": "P006", "slot_id": "Y-201", "reason": "Follow-up visit"})
    assert r.is_error and "not on your panel" in r.content[0].text


async def test_referral_requires_named_clinician(sched):
    r = await call(sched, "scheduling_prepare_referral",
                   {"patient_id": "P003", "specialty": "orthopedics", "referring_clinician": "", "reason": "Wound check"})
    assert r.is_error


async def test_approved_booking_executes_once_as_approver(sched, settings):
    request_id = await _prepare_booking(sched)
    token = _approve(settings, request_id)
    result = await WriteService(settings).execute(request_id, token)
    booked = json.loads((settings.state_dir / "bookings.json").read_text())
    assert booked["Y-201"]["booked_by"] == "coord.alice" and booked["Y-201"]["patient_id"] == "P001"
    # Idempotent repeat: same result, no second booking.
    assert await WriteService(settings).execute(request_id, token) == result
    # The booked slot is no longer offered.
    r = await call(sched, "scheduling_find_slots", {"specialty": "cardiology"})
    assert "Y-201" not in [s["slot_id"] for s in r.structured_content["slots"]]


async def test_unapproved_request_cannot_execute(sched, settings):
    request_id = await _prepare_booking(sched)
    forged = ApprovalSigner(settings).issue(RequestStore(settings).get(request_id), "coord.alice")
    with pytest.raises(ApprovalError, match="not approved"):
        await WriteService(settings).execute(request_id, forged)


async def test_tampered_parameters_after_approval_are_refused(sched, settings):
    request_id = await _prepare_booking(sched)
    token = _approve(settings, request_id)
    store = RequestStore(settings)
    params = store.get(request_id)["params"] | {"patient_id": "P002"}
    store.update(request_id, params=params)
    with pytest.raises(ApprovalError, match="changed after approval"):
        await WriteService(settings).execute(request_id, token)


async def test_forged_signature_is_refused(sched, settings):
    request_id = await _prepare_booking(sched)
    body, _ = _approve(settings, request_id).rsplit(".", 1)
    with pytest.raises(ApprovalError, match="signature"):
        await WriteService(settings).execute(request_id, body + ".deadbeef")


async def test_approval_for_another_request_is_refused(sched, settings):
    first = await _prepare_booking(sched, "Y-201")
    second = await _prepare_booking(sched, "X-101")
    token = _approve(settings, first)
    RequestStore(settings).update(second, status="approved")
    with pytest.raises(ApprovalError, match="different request"):
        await WriteService(settings).execute(second, token)


async def test_expired_approval_is_refused(sched, settings):
    request_id = await _prepare_booking(sched)
    store = RequestStore(settings)
    store.update(request_id, status="approved")
    token = ApprovalSigner(settings).issue(store.get(request_id), "coord.alice", now=0)
    with pytest.raises(ApprovalError, match="expired"):
        await WriteService(settings).execute(request_id, token)


async def test_replayed_approval_nonce_is_refused(settings):
    signer = ApprovalSigner(settings)
    signer.consume("abc")
    with pytest.raises(ApprovalError, match="already used"):
        signer.consume("abc")


async def test_rejected_request_never_executes(sched, settings):
    request_id = await _prepare_booking(sched)
    store = RequestStore(settings)
    token = ApprovalSigner(settings).issue(store.get(request_id), "coord.alice")
    store.update(request_id, status="rejected")
    with pytest.raises(ApprovalError):
        await WriteService(settings).execute(request_id, token)


async def test_writes_are_audited_with_request_and_both_people(sched, settings, audit):
    request_id = await _prepare_booking(sched)
    await WriteService(settings).execute(request_id, _approve(settings, request_id))
    writes = [e for e in audit.entries() if e["server"] == "write_service"]
    assert [e["outcome"] for e in writes] == ["attempt", "ok"]
    assert writes[-1]["request_id"] == request_id and writes[-1]["prepared_by"] == "coord.alice"
    assert audit.verify() == (True, "ok")


async def test_approved_referral_is_sent(sched, settings):
    r = await call(sched, "scheduling_prepare_referral",
                   {"patient_id": "P003", "specialty": "orthopedics", "referring_clinician": "Dr. Bone",
                    "reason": "Post-ORIF wound check within 14 days"})
    request_id = r.structured_content["request_id"]
    result = await WriteService(settings).execute(request_id, _approve(settings, request_id))
    assert result["referral_id"].startswith("REF-")


async def test_circuit_breaker_opens_then_recovers():
    now = [0.0]
    breaker = CircuitBreaker(threshold=3, reset_after_s=30, clock=lambda: now[0])

    async def failing():
        raise BackendUnavailable("down")

    async def working():
        return "ok"

    with pytest.raises(BackendUnavailable):
        await call_backend(failing, breaker=breaker, timeout_s=1, attempts=3, base_delay_s=0)
    assert breaker.state == "open"
    with pytest.raises(CircuitOpen):
        await call_backend(working, breaker=breaker, timeout_s=1, attempts=1)
    now[0] = 31
    assert breaker.state == "half_open"
    assert await call_backend(working, breaker=breaker, timeout_s=1) == "ok"
    assert breaker.state == "closed"
