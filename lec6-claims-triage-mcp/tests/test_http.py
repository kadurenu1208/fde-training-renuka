"""SEC-07 caller authentication, SEC-08 over the real transport, SEC-22 Origin check; server on a local port.

Covers: T-011, T-012, T-033.
"""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator

import httpx2
import jwt
import pytest
import uvicorn
from mcp import Client
from mcp.client.streamable_http import streamable_http_client

from cdm.auth import mint_caller_token
from cdm.server import create_http_app
from tests.conftest import CALLER_KEY, NOW

pytestmark = pytest.mark.http
T0 = int(NOW.timestamp())


@pytest.fixture
def base_url(settings) -> Iterator[tuple[str, object]]:
    app, server = create_http_app(settings)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    srv = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="error"))
    thread = threading.Thread(target=srv.run, daemon=True)
    thread.start()
    for _ in range(100):
        if srv.started:
            break
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}", server
    srv.should_exit = True
    thread.join(5)
    server.conn.close()


def token(client_id: str = "intake", **kw) -> str:
    return mint_caller_token(CALLER_KEY, client_id, now=T0, **kw)


INIT = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "0"}}}
HDRS = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}


def post(url: str, bearer: str | None, **headers: str) -> httpx2.Response:
    h = {**HDRS, **headers}
    if bearer:
        h["Authorization"] = f"Bearer {bearer}"
    return httpx2.post(f"{url}/mcp", json=INIT, headers=h, timeout=10)


def test_health_needs_no_token_and_returns_no_data(base_url):
    url, _ = base_url
    r = httpx2.get(f"{url}/health", timeout=5)
    assert r.status_code == 200 and r.json() == {"status": "ok"}


@pytest.mark.parametrize(("bearer", "reason"), [
    (None, "missing_token"),
    (mint_caller_token(CALLER_KEY, "intake", now=T0 - 3600), "expired"),
    (mint_caller_token(CALLER_KEY, "intake", now=T0, audience="another-api"), "wrong_audience"),
    (mint_caller_token(b"not-the-key-" + b"z" * 32, "intake", now=T0), "bad_signature"),
    (mint_caller_token(CALLER_KEY, "billing", now=T0), "unknown_client"),
    (mint_caller_token(CALLER_KEY, "intake", now=T0, lifetime=3600), "lifetime"),
    (jwt.encode({"client_id": "intake"}, CALLER_KEY, algorithm="HS256"), "invalid"),  # right key, required claims missing
])
def test_bad_tokens_get_401_with_no_tool_information(base_url, db, bearer, reason):
    url, _ = base_url
    r = post(url, bearer)
    assert r.status_code == 401 and r.json() == {"error": "unauthenticated"}
    row = db.execute("SELECT result_code, detail FROM audit_log ORDER BY seq DESC LIMIT 1").fetchone()
    assert tuple(row) == ("UNAUTHENTICATED", reason)


def test_foreign_browser_origin_is_rejected(base_url):
    url, _ = base_url
    r = post(url, token(), Origin="https://evil.example")
    assert r.status_code == 403


def test_valid_token_is_accepted(base_url):
    url, _ = base_url
    assert post(url, token()).status_code == 200


@pytest.mark.parametrize(("client_id", "expected"), [
    ("intake", {"list_new_claims"}),
    ("review-approval", {"prepare_writeback", "commit_writeback"}),
])
async def test_tools_list_over_http_is_filtered_by_the_token(base_url, client_id, expected):
    url, _ = base_url
    async with httpx2.AsyncClient(headers={"Authorization": f"Bearer {token(client_id)}"}, timeout=10) as http:
        async with Client(streamable_http_client(f"{url}/mcp", http_client=http)) as c:
            names = {t.name for t in (await c.list_tools()).tools}
            assert names == expected
            r = await c.call_tool("get_claim", {"claim_number": "CLM-2027-000101", "view": "full"})
            assert r.is_error and r.structured_content["error"]["code"] == "FORBIDDEN"
