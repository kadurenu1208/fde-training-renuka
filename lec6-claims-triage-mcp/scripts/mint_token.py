"""Lab issuer: print a caller token or an approver assertion signed with the keys in ./secrets.

    uv run python scripts/mint_token.py caller triage-graph
    uv run python scripts/mint_token.py assertion adj.kim [--role supervisor]

Implements: T-011, T-024 (lab minting). Tokens are short-lived (caller 10 min, assertion 4 min).
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from cdm.auth import mint_assertion, mint_caller_token  # noqa: E402

SECRETS = Path(__file__).resolve().parent.parent / "secrets"


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("kind", choices=["caller", "assertion"])
    p.add_argument("subject", help="client_id for a caller token, user id for an assertion")
    p.add_argument("--role", default="adjuster")
    a = p.parse_args()
    now = int(time.time())
    if a.kind == "caller":
        print(mint_caller_token((SECRETS / "caller_jwt_key").read_bytes().strip(), a.subject, now=now))
    else:
        print(mint_assertion((SECRETS / "approver_jwt_key").read_bytes().strip(), a.subject, now=now, roles=[a.role]))


if __name__ == "__main__":
    main()
