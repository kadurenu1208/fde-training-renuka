"""Per-user identity, token vault and patient pinning.

Every backend call runs with the coordinator's own token for that system (BR-04, FR-09). Tokens are
fetched from the vault at call time and never appear in tool output or the audit log (BR-05, NFR-01).
A coordinator can only read patients on their panel (patient pinning, threat model SEC-08).
"""

from __future__ import annotations

import json

from mcp.server.mcpserver.exceptions import ToolError

from cca.settings import Settings


class TokenVault:
    def __init__(self, settings: Settings):
        self._data = json.loads((settings.data_dir / "vault.json").read_text())

    def token_for(self, user: str, system: str) -> str:
        try:
            return self._data[user][system]
        except KeyError:
            raise ToolError(
                f"No linked account for system '{system}'. Ask the coordinator to link their {system} account."
            ) from None


class Panels:
    def __init__(self, settings: Settings):
        self._data = json.loads((settings.data_dir / "panels.json").read_text())

    def patients_for(self, user: str) -> list[str]:
        if user not in self._data or user.startswith("_"):
            raise ToolError(f"Unknown coordinator '{user}'.")
        return list(self._data[user])

    def require(self, user: str, patient_id: str) -> None:
        if patient_id not in self.patients_for(user):
            raise ToolError(
                f"Patient {patient_id} is not on your panel, so access is refused and recorded. "
                "Use ehr_list_patients to see the patients you can access."
            )
