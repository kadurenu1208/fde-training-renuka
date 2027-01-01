"""Capability allow-list (implementation plan T-020, IT-08): the MCP servers the model talks to expose
no tool that writes to an EHR or books/refers directly."""

from __future__ import annotations

from mcp import Client

EHR_ALLOWED = {"ehr_list_patients", "ehr_get_patient_summary", "ehr_get_discharge_info"}
SCHED_ALLOWED = {
    "scheduling_find_slots", "scheduling_prepare_booking", "scheduling_prepare_referral",
    "scheduling_get_request_status",
}


async def _tools(server):
    async with Client(server) as client:
        return (await client.list_tools()).tools


async def test_ehr_server_is_read_only(ehr):
    tools = await _tools(ehr)
    assert {t.name for t in tools} == EHR_ALLOWED
    for t in tools:
        assert t.annotations.read_only_hint is True, t.name
        assert t.annotations.destructive_hint is False, t.name


async def test_scheduling_server_has_no_direct_write(sched):
    tools = await _tools(sched)
    assert {t.name for t in tools} == SCHED_ALLOWED
    assert not any(word in t.name for t in tools for word in ("book_", "execute", "send", "create_referral"))
    for t in tools:
        assert t.annotations.destructive_hint is False, t.name


async def test_every_tool_has_a_description_and_schema(ehr, sched):
    for server in (ehr, sched):
        for t in await _tools(server):
            assert t.description and len(t.description) > 30, t.name
            assert t.input_schema["type"] == "object", t.name
