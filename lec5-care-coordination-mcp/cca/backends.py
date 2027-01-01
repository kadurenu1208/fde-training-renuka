"""Synthetic stand-ins for the two EHRs, the three scheduling systems and the referral target.

Each backend accepts only a per-user token issued for that system, and records which user it saw in
`access_log`, so tests can check calls run as the coordinator (FR-09 AC1). CCA_DOWN and CCA_SLOW
inject outages and latency.
"""

from __future__ import annotations

import asyncio
import json
import threading
from datetime import timedelta
from typing import Any

from cca.resilience import BackendUnavailable
from cca.settings import Settings

_lock = threading.Lock()


class Backend:
    system: str

    def __init__(self, system: str, settings: Settings):
        self.system = system
        self.settings = settings
        vault = json.loads((settings.data_dir / "vault.json").read_text())
        self._token_owner = {
            tokens[system]: user for user, tokens in vault.items() if not user.startswith("_") and system in tokens
        }
        self.access_log: list[str] = []

    async def _enter(self, token: str) -> str:
        if self.system in self.settings.down:
            raise BackendUnavailable(f"{self.system} unavailable")
        if delay := self.settings.slow.get(self.system):
            await asyncio.sleep(delay)
        user = self._token_owner.get(token)
        if user is None:
            raise PermissionError(f"{self.system}: invalid token")
        self.access_log.append(user)
        return user


class EhrBackend(Backend):
    def __init__(self, system: str, settings: Settings):
        super().__init__(system, settings)
        self._data = json.loads((settings.data_dir / f"{system}.json").read_text())

    @property
    def label(self) -> str:
        return self._data["_system"]

    async def get_patient(self, token: str, patient_id: str) -> dict[str, Any] | None:
        await self._enter(token)
        return self._data["patients"].get(patient_id)


class SchedulingBackend(Backend):
    def __init__(self, system: str, settings: Settings):
        super().__init__(system, settings)
        self._data = json.loads((settings.data_dir / "schedules.json").read_text())[system]
        self._bookings_path = settings.state_dir / "bookings.json"

    @property
    def label(self) -> str:
        return self._data["name"]

    def _booked(self) -> dict[str, Any]:
        return json.loads(self._bookings_path.read_text()) if self._bookings_path.exists() else {}

    def _slot(self, slot: dict[str, Any]) -> dict[str, Any]:
        start = self.settings.today + timedelta(days=slot["day_offset"])
        return {
            "slot_id": slot["id"],
            "system": self.system,
            "specialty": slot["specialty"],
            "provider": slot["provider"],
            "location": slot["location"],
            "date": start.isoformat(),
            "time": slot["time"],
            "minutes": slot["minutes"],
        }

    async def find_slots(self, token: str, specialty: str, within_days: int) -> list[dict[str, Any]]:
        await self._enter(token)
        booked = self._booked()
        return [
            self._slot(s)
            for s in self._data["slots"]
            if s["specialty"] == specialty and 0 <= s["day_offset"] <= within_days and s["id"] not in booked
        ]

    async def get_slot(self, token: str, slot_id: str) -> dict[str, Any] | None:
        await self._enter(token)
        if slot_id in self._booked():
            return None
        return next((self._slot(s) for s in self._data["slots"] if s["id"] == slot_id), None)

    async def book(self, token: str, slot_id: str, patient_id: str, reference: str) -> dict[str, Any]:
        user = await self._enter(token)
        with _lock:
            booked = self._booked()
            if slot_id in booked:
                raise ValueError(f"slot {slot_id} is already booked")
            booked[slot_id] = {"patient_id": patient_id, "booked_by": user, "reference": reference}
            self._bookings_path.parent.mkdir(parents=True, exist_ok=True)
            self._bookings_path.write_text(json.dumps(booked, indent=2))
        return {"confirmation": f"{self.system.upper()}-CONF-{reference[-8:]}", "slot_id": slot_id}


class ReferralBackend(Backend):
    def __init__(self, settings: Settings):
        super().__init__("referral", settings)
        self._path = settings.state_dir / "referrals.json"

    async def create(self, token: str, payload: dict[str, Any], reference: str) -> dict[str, Any]:
        user = await self._enter(token)
        with _lock:
            referrals = json.loads(self._path.read_text()) if self._path.exists() else {}
            referrals[reference] = {**payload, "sent_by": user}
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.write_text(json.dumps(referrals, indent=2))
        return {"referral_id": f"REF-{reference[-8:]}"}


EHR_SYSTEMS = ("ehr_a", "ehr_b")
SCHEDULING_SYSTEMS = ("sched_x", "sched_y", "sched_z")
