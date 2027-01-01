"""End-to-end demo against the running container, over Streamable HTTP with real caller tokens (MT-31, T-032).

    uv run python scripts/demo.py [--url http://127.0.0.1:8000/mcp]

Walks the lab flow: intake lists new claims -> the triage graph reads a claim, its documents and an injected
statement -> the graph is refused a write tool -> the review service prepares and commits a write-back and
replays the commit -> jobs reads regulatory dates and routes a claim to the manual queue.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import httpx2
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from cdm.auth import mint_assertion, mint_caller_token  # noqa: E402

SECRETS = Path(__file__).resolve().parent.parent / "secrets"
CALLER_KEY = (SECRETS / "caller_jwt_key").read_bytes().strip()
APPROVER_KEY = (SECRETS / "approver_jwt_key").read_bytes().strip()


def show(title: str, body: Any, limit: int = 900) -> None:
    text = json.dumps(body, indent=1)
    print(f"\n== {title}\n{text[:limit]}{' ...' if len(text) > limit else ''}")


async def as_caller(url: str, client_id: str, calls: list[tuple[str, dict[str, Any]]]) -> list[dict[str, Any]]:
    token = mint_caller_token(CALLER_KEY, client_id, now=int(time.time()))
    out = []
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token}"}, timeout=30) as http:
        async with Client(streamable_http_client(url, http_client=http)) as c:
            tools = sorted(t.name for t in (await c.list_tools()).tools)
            print(f"\n### {client_id} sees {len(tools)} tools: {', '.join(tools)}")
            for name, args in calls:
                r = await c.call_tool(name, args)
                out.append(r.structured_content)
                show(f"{client_id} -> {name}", r.structured_content)
    return out


async def main(url: str) -> None:
    since = (datetime.now(UTC) - timedelta(days=6)).strftime("%Y-%m-%dT%H:%M:%SZ")
    claim = "CLM-2027-000101"
    await as_caller(url, "intake", [("list_new_claims", {"since": since})])
    await as_caller(url, "triage-graph", [
        ("get_claim", {"claim_number": claim, "view": "routing"}),
        ("list_documents", {"claim_number": claim}),
        ("get_document_text", {"claim_number": claim, "document_id": "DOC-00000412", "page_from": 1, "page_to": 1}),
        ("get_document_text", {"claim_number": "CLM-2027-000102", "document_id": "DOC-00000501", "page_from": 1, "page_to": 1}),
        ("commit_writeback", {"approval_token": "cwt_" + "A" * 43, "approver_assertion": "a.b.c"}),
    ])
    payload = {"summary": "Water damage at the insured warehouse; coverage depends on the maintenance exclusion.",
               "coverage_indication": "possible_exclusion", "assignment": "FIELD_ADJUSTER",
               "next_actions": ["Request the roof maintenance contract.", "Schedule a field inspection."],
               "package_hash": "a" * 64}
    version = int(time.time()) % 900 + 1  # a fresh package version per demo run
    assertion = mint_assertion(APPROVER_KEY, "adj.kim", now=int(time.time()))
    [prep] = await as_caller(url, "review-approval", [("prepare_writeback", {
        "claim_number": claim, "package_version": version, "payload": payload, "approver_assertion": assertion})])
    if "approval_token" in prep:
        commit = {"approval_token": prep["approval_token"], "approver_assertion": assertion}
        await as_caller(url, "review-approval", [("commit_writeback", commit), ("commit_writeback", commit)])
    await as_caller(url, "jobs", [
        ("get_claim_dates", {"claim_numbers": [claim, "CLM-2027-000104", "CLM-2099-000001"]}),
        ("route_to_manual_queue", {"claim_number": "CLM-2027-000104", "run_id": "dlq_demo-0001", "reason_code": "DLQ"}),
    ])


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", default="http://127.0.0.1:8000/mcp")
    asyncio.run(main(ap.parse_args().url))
