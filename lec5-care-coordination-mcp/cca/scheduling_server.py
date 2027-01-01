"""Scheduling MCP server: find slots across three scheduling systems and prepare (not perform) writes.

Implements FR-04, FR-05 (prepare), FR-06/FR-07 (via approval), FR-15, BR-01, BR-03, BR-10.
`scheduling_prepare_booking` and `scheduling_prepare_referral` only create a pending request. Booking or
referring happens in the write service after a person approves it with approve.py; the model has no
tool that can do it (threat model: excessive agency, injected instructions).

Run:  CCA_USER=coord.alice uv run python -m cca.scheduling_server
"""

from __future__ import annotations

import asyncio
from typing import Annotated, Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations
from pydantic import Field

from cca.approvals import RequestStore
from cca.backends import SCHEDULING_SYSTEMS, SchedulingBackend
from cca.guard import Guard
from cca.settings import Settings

Specialty = Literal["cardiology", "pulmonology", "orthopedics", "primary_care", "physical_therapy"]
PatientId = Annotated[str, Field(pattern=r"^P\d{3}$", description="Patient ID from ehr_list_patients, e.g. 'P001'.")]

READ_ONLY = ToolAnnotations(read_only_hint=True, destructive_hint=False, idempotent_hint=True, open_world_hint=True)
PREPARE = ToolAnnotations(read_only_hint=False, destructive_hint=False, idempotent_hint=False, open_world_hint=False)


def create_server(settings: Settings) -> MCPServer:
    guard = Guard(settings, "scheduling_mcp")
    systems = {s: SchedulingBackend(s, settings) for s in SCHEDULING_SYSTEMS}
    requests = RequestStore(settings)
    mcp = MCPServer(
        "scheduling_mcp",
        instructions=(
            "Find appointment slots across three scheduling systems and prepare bookings or referrals. "
            "Preparing creates a pending request only; a care coordinator must approve it outside this "
            "conversation before anything is booked or sent."
        ),
    )

    @mcp.tool(name="scheduling_find_slots", annotations=READ_ONLY, structured_output=True)
    async def scheduling_find_slots(
        specialty: Specialty,
        within_days: Annotated[int, Field(ge=1, le=60, description="Search window from today, in days.")] = 14,
        limit: Annotated[int, Field(ge=1, le=50)] = 10,
    ) -> dict[str, Any]:
        """Find open slots for a specialty across scheduling systems X, Y and Z, earliest first.

        Each slot has a `slot_id` and `system` to pass to scheduling_prepare_booking.
        `unavailable_systems` names systems that did not respond; results are then incomplete.
        """
        params = {"specialty": specialty, "within_days": within_days}
        async with guard.tool_call("scheduling_find_slots", params):
            results = await asyncio.gather(*(
                guard.call_or_unavailable(s, lambda tok, b=b: b.find_slots(tok, specialty, within_days))
                for s, b in systems.items()
            ))
            slots, unavailable = [], []
            for system, (found, ok) in zip(systems, results, strict=True):
                if ok:
                    slots.extend(found or [])
                else:
                    unavailable.append(system)
            slots.sort(key=lambda s: (s["date"], s["time"]))
            return {
                "specialty": specialty,
                "slots": slots[:limit],
                "total_found": len(slots),
                "unavailable_systems": unavailable,
                "complete": not unavailable,
            }

    @mcp.tool(name="scheduling_prepare_booking", annotations=PREPARE, structured_output=True)
    async def scheduling_prepare_booking(
        patient_id: PatientId,
        slot_id: Annotated[str, Field(pattern=r"^[XYZ]-\d{3}$", description="slot_id from scheduling_find_slots.")],
        reason: Annotated[str, Field(min_length=5, max_length=300, description="Why this appointment is needed.")],
    ) -> dict[str, Any]:
        """Prepare a booking for coordinator approval. Nothing is booked yet.

        Checks the patient is on your panel and the slot is still open, then returns a `request_id`
        with status 'pending_approval'. Tell the coordinator to review and approve it.
        """
        params = {"patient_id": patient_id, "slot_id": slot_id}
        async with guard.tool_call("scheduling_prepare_booking", params) as audit_extra:
            guard.require_patient(patient_id)
            system = {"X": "sched_x", "Y": "sched_y", "Z": "sched_z"}[slot_id[0]]
            slot, ok = await guard.call_or_unavailable(system, lambda tok: systems[system].get_slot(tok, slot_id))
            if not ok:
                raise ToolError(f"{system} is not responding, so the slot cannot be checked. Try again shortly.")
            if slot is None:
                raise ToolError(f"Slot {slot_id} is not open any more. Call scheduling_find_slots again.")
            summary = (f"Book {patient_id} with {slot['provider']} ({slot['specialty']}) at {slot['location']} "
                       f"on {slot['date']} {slot['time']}. Reason: {reason}")
            req = requests.create("book", {"patient_id": patient_id, "slot_id": slot_id, "system": system,
                                           "reason": reason}, guard.user, summary)
            audit_extra["request_id"] = req["request_id"]
            return {"request_id": req["request_id"], "status": req["status"], "summary": summary,
                    "next_step": "A coordinator must approve this request before it is booked."}

    @mcp.tool(name="scheduling_prepare_referral", annotations=PREPARE, structured_output=True)
    async def scheduling_prepare_referral(
        patient_id: PatientId,
        specialty: Specialty,
        referring_clinician: Annotated[str, Field(min_length=3, max_length=100,
                                                  description="Named clinician responsible for the referral.")],
        reason: Annotated[str, Field(min_length=5, max_length=500)],
        urgency: Literal["routine", "urgent"] = "routine",
    ) -> dict[str, Any]:
        """Prepare a referral for coordinator approval. Nothing is sent yet.

        A named referring clinician is required. Returns a `request_id` with status 'pending_approval'.
        """
        params = {"patient_id": patient_id, "specialty": specialty, "urgency": urgency}
        async with guard.tool_call("scheduling_prepare_referral", params) as audit_extra:
            guard.require_patient(patient_id)
            summary = (f"Refer {patient_id} to {specialty} ({urgency}), referring clinician {referring_clinician}. "
                       f"Reason: {reason}")
            req = requests.create("refer", {"patient_id": patient_id, "specialty": specialty, "urgency": urgency,
                                            "referring_clinician": referring_clinician, "reason": reason},
                                  guard.user, summary)
            audit_extra["request_id"] = req["request_id"]
            return {"request_id": req["request_id"], "status": req["status"], "summary": summary,
                    "next_step": "A coordinator must approve this request before it is sent."}

    @mcp.tool(name="scheduling_get_request_status", annotations=READ_ONLY, structured_output=True)
    async def scheduling_get_request_status(
        request_id: Annotated[str, Field(pattern=r"^wrq_[0-9a-f]{12}$")],
    ) -> dict[str, Any]:
        """Get the status of a request you prepared: pending_approval, approved, rejected, executed or failed."""
        async with guard.tool_call("scheduling_get_request_status", {"request_id": request_id}):
            req = requests.get(request_id)
            if req is None or req["prepared_by"] != guard.user:
                raise ToolError(f"No request {request_id} prepared by you.")
            return {k: req.get(k) for k in ("request_id", "kind", "status", "summary", "result")}

    return mcp


if __name__ == "__main__":
    create_server(Settings.from_env()).run()
