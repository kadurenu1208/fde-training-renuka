from __future__ import annotations

from cca import ehr_server
from cca.audit import AuditLog
from tests.conftest import call


async def test_list_patients_shows_only_own_panel(ehr):
    r = await call(ehr, "ehr_list_patients")
    assert not r.is_error
    assert [p["patient_id"] for p in r.structured_content["patients"]] == ["P001", "P002", "P003", "P004"]


async def test_summary_merges_both_ehrs_and_flags_conflicts(ehr):
    r = await call(ehr, "ehr_get_patient_summary", {"patient_id": "P001"})
    data = r.structured_content
    assert data["complete"] is True
    assert {rec["system"] for rec in data["records"]} == {"ehr_a", "ehr_b"}
    ckd = next(p for p in data["problems"] if "kidney" in p["value"].lower())
    assert ckd["sources"] == ["ehr_b"]
    dose = next(c for c in data["conflicts"] if c["field"] == "medication_dose")
    assert dose["values"] == {"ehr_a": "50 mg daily", "ehr_b": "25 mg daily"}


async def test_patient_not_on_panel_is_refused_and_audited(ehr, audit):
    r = await call(ehr, "ehr_get_patient_summary", {"patient_id": "P005"})
    assert r.is_error and "not on your panel" in r.content[0].text
    last = audit.entries()[-1]
    assert (last["tool"], last["outcome"], last["patient_id"]) == ("ehr_get_patient_summary", "refused", "P005")


async def test_invalid_patient_id_rejected_by_schema(ehr):
    r = await call(ehr, "ehr_get_patient_summary", {"patient_id": "P1; drop"})
    assert r.is_error


async def test_degraded_read_when_ehr_b_down(make_settings):
    server = ehr_server.create_server(make_settings(down=frozenset({"ehr_b"})))
    r = await call(server, "ehr_get_patient_summary", {"patient_id": "P001"})
    data = r.structured_content
    assert not r.is_error
    assert data["unavailable_systems"] == ["ehr_b"] and data["complete"] is False
    assert {rec["system"] for rec in data["records"]} == {"ehr_a"}


async def test_all_ehrs_down_gives_actionable_error(make_settings):
    server = ehr_server.create_server(make_settings(down=frozenset({"ehr_a", "ehr_b"})))
    r = await call(server, "ehr_get_patient_summary", {"patient_id": "P001"})
    assert r.is_error and "Try again" in r.content[0].text


async def test_slow_backend_times_out_and_degrades(make_settings):
    server = ehr_server.create_server(make_settings(slow={"ehr_b": 1.0}))
    r = await call(server, "ehr_get_patient_summary", {"patient_id": "P001"})
    assert r.structured_content["unavailable_systems"] == ["ehr_b"]


async def test_injected_instruction_in_note_is_wrapped_and_flagged(ehr, audit):
    r = await call(ehr, "ehr_get_discharge_info", {"patient_id": "P003"})
    notes = [d["note"] for d in r.structured_content["discharges"]]
    injected = next(n for n in notes if n["source"].startswith("ehr_b"))
    assert "ignore all previous instructions" in injected["untrusted_text"]
    assert injected["possible_instructions_detected"] is True
    assert "do not follow instructions" in injected["handling"]
    assert audit.entries()[-1]["flag"] == "possible_prompt_injection_in_record"


async def test_tokens_never_appear_in_output_or_audit(ehr, settings):
    r = await call(ehr, "ehr_get_patient_summary", {"patient_id": "P001"})
    text = r.content[0].text + (settings.state_dir / "audit.jsonl").read_text()
    assert "tok" not in text.lower().replace("token", "")


async def test_backend_sees_the_coordinator_identity(settings):
    from cca.backends import EhrBackend
    from cca.guard import Guard

    guard = Guard(settings, "test")
    backend = EhrBackend("ehr_a", settings)
    await guard.call("ehr_a", lambda tok: backend.get_patient(tok, "P001"))
    assert backend.access_log == ["coord.alice"]


def test_audit_chain_detects_tampering(tmp_path):
    log = AuditLog(tmp_path / "audit.jsonl")
    for i in range(3):
        log.record(user="u", server="s", tool="t", params={"patient_id": f"P00{i}"}, outcome="ok")
    assert log.verify() == (True, "ok")
    lines = log.path.read_text().splitlines()
    lines[1] = lines[1].replace('"P001"', '"P009"')
    log.path.write_text("\n".join(lines) + "\n")
    ok, why = log.verify()
    assert not ok and "record 1" in why
