"""Claims Data MCP server: the per-call pipeline and the Streamable HTTP app.

Per call: caller -> allow-list (default deny) -> rate limit -> schema validation -> handler -> outbound masking
pass -> size cap -> audit in the same transaction -> commit. Any failure to audit rolls the call back.

Implements: T-006, T-013, T-014, T-018, T-028, SEC-06, SEC-07, SEC-08, SEC-09, SEC-10, SEC-19, SEC-20, SEC-22; API spec section 6.1.
"""

from __future__ import annotations

import asyncio
import json
import logging
import time
import uuid
from collections import defaultdict, deque
from collections.abc import Awaitable, Callable
from typing import Any

from mcp.server import MCPServer
from mcp.server.auth.middleware.auth_context import get_access_token
from mcp.server.auth.settings import AuthSettings
from mcp.server.transport_security import TransportSecuritySettings
from mcp.types import CallToolResult, TextContent, ToolAnnotations
from mcp.types import Tool as MCPTool
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from cdm import contract, tools, writeback
from cdm.audit import Audit, AuditUnavailable, args_sha256
from cdm.auth import CallerTokenVerifier, auth_failure
from cdm.db import connect
from cdm.errors import ToolFailure
from cdm.masking import MaskContext, MaskingError
from cdm.settings import Settings

log = logging.getLogger("cdm")

MAX_RESPONSE_BYTES = 1_000_000
# Values that are opaque by construction (hashes, tokens, keys): the outbound masking pass skips them.
_OPAQUE_KEYS = {"approval_token", "payload_sha256", "package_hash", "idempotency_key", "request_id", "legacy_reference"}

Handler = Callable[[tools.Call, dict[str, Any]], dict[str, Any] | Awaitable[dict[str, Any]]]
HANDLERS: dict[str, Handler] = {
    "list_new_claims": tools.list_new_claims,
    "get_claim": tools.get_claim,
    "list_documents": tools.list_documents,
    "get_document_text": tools.get_document_text,
    "get_prior_claims": tools.get_prior_claims,
    "get_claim_dates": tools.get_claim_dates,
    "route_to_manual_queue": tools.route_to_manual_queue,
    "prepare_writeback": writeback.prepare_writeback,
    "commit_writeback": writeback.commit_writeback,
}
assert set(HANDLERS) == set(contract.BY_NAME), "handlers and contract must list the same nine tools"


def _mask_out(value: Any, ctx: MaskContext, key: str | None = None) -> Any:
    if isinstance(value, dict):
        return {k: _mask_out(v, ctx, k) for k, v in value.items()}
    if isinstance(value, list):
        return [_mask_out(v, ctx, key) for v in value]
    if isinstance(value, str) and key not in _OPAQUE_KEYS:
        return ctx.mask(value)
    return value


class ClaimsDataServer(MCPServer):
    def __init__(self, settings: Settings, *, fixed_caller: str | None = None, http: bool = False) -> None:
        kwargs: dict[str, Any] = {}
        if http:
            kwargs = {
                "token_verifier": CallerTokenVerifier(settings),
                "auth": AuthSettings(issuer_url="https://issuer.cdm-lab.invalid",
                                     resource_server_url="http://claims-data-mcp:8000/mcp",
                                     validate_token_resource=False),  # CallerTokenVerifier checks aud itself
            }
        super().__init__(name="claims-data-mcp", version="0.1.0",
                         instructions="Claims Data MCP server (lab). Tools are filtered per service identity.", **kwargs)
        self.cdm_settings = settings
        self.conn = connect(settings.db_path)
        self.audit = Audit(self.conn, settings)
        self.fixed_caller = fixed_caller  # in-memory / test transport only; HTTP always uses the bearer token
        self.forbidden_calls: dict[tuple[str | None, str], int] = defaultdict(int)
        self._calls: dict[str, deque[float]] = defaultdict(deque)
        self._lock = asyncio.Lock()  # single SQLite writer: calls are serialised

    # -- identity and listing ----------------------------------------------------------------------------

    def caller(self) -> str | None:
        token = get_access_token()
        return token.client_id if token is not None else self.fixed_caller

    async def list_tools(self) -> list[MCPTool]:
        return [
            MCPTool(
                name=t.name,
                description=t.description,
                input_schema=contract.schema(f"{t.name}.input"),
                output_schema=contract.schema(f"{t.name}.output"),
                annotations=ToolAnnotations(read_only_hint=t.read_only, destructive_hint=t.destructive,
                                            idempotent_hint=t.idempotent, open_world_hint=False),
            )
            for t in contract.allowed_tools(self.caller())
        ]

    # -- the call pipeline --------------------------------------------------------------------------------

    def _rate_limited(self, caller: str) -> int | None:
        limit = self.cdm_settings.rate_limit_per_caller.get(caller, self.cdm_settings.rate_limit_default)
        now = self.cdm_settings.monotonic()
        window = self._calls[caller]
        while window and now - window[0] >= 60:
            window.popleft()
        if len(window) >= limit:
            return max(1, int(60 - (now - window[0])) + 1)
        window.append(now)
        return None

    async def call_tool(self, name: str, arguments: dict[str, Any], context: Any = None) -> CallToolResult:  # type: ignore[override]
        async with self._lock:
            return await self._call(name, arguments or {})

    async def _call(self, name: str, args: dict[str, Any]) -> CallToolResult:
        started = time.monotonic()
        request_id = uuid.uuid4().hex[:16]
        caller = self.caller()
        call = tools.Call(settings=self.cdm_settings, conn=self.conn, caller=caller or "")
        record: dict[str, Any] = {"request_id": request_id, "client_id": caller, "tool": name, "args_sha256": args_sha256(args)}
        failure_detail: str | None = None
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            spec = contract.BY_NAME.get(name)
            if spec is None or caller not in spec.callers:
                self.forbidden_calls[(caller, name)] += 1
                raise ToolFailure("FORBIDDEN", detail="not_allowed")
            if (retry := self._rate_limited(caller or "")) is not None:
                raise ToolFailure("RATE_LIMITED", retry_after_seconds=retry)
            if errors := contract.validate(f"{name}.input", args):
                code = "PAYLOAD_INVALID" if name == "prepare_writeback" and all(e["path"].startswith("/payload") for e in errors) else "VALIDATION_ERROR"
                raise ToolFailure(code, field_errors=errors)
            out = HANDLERS[name](call, args)
            result = await out if asyncio.iscoroutine(out) else out
            result = _mask_out(result, call.ctx)
            if isinstance(result.get("masking"), dict):
                result["masking"]["masks_applied"] = call.ctx.masks_applied()
            if len(json.dumps(result)) > MAX_RESPONSE_BYTES:
                raise ToolFailure("RESPONSE_TOO_LARGE")
            code, is_error = "OK", False
        except ToolFailure as failure:
            result, code, is_error = failure.body(request_id), failure.code, True
            failure_detail = failure.detail
        except (MaskingError, Exception) as exc:  # unexpected: undo any effect, report nothing specific
            log.exception("tool %s failed", name, exc_info=exc)
            self.conn.execute("ROLLBACK")
            self.conn.execute("BEGIN IMMEDIATE")
            call.audit.pop("legacy_reference", None)
            result, code, is_error = ToolFailure("INTERNAL").body(request_id), "INTERNAL", True
        record.update(call.audit)
        record.setdefault("detail", failure_detail)
        record.update(ts=tools.iso(self.cdm_settings.now()), result_code=code,
                      masks_applied=call.ctx.masks_applied(), latency_ms=int((time.monotonic() - started) * 1000))
        try:
            row = self.audit.insert(record)
            self.conn.execute("COMMIT")
        except AuditUnavailable:
            self.conn.execute("ROLLBACK")
            result, is_error = ToolFailure("AUDIT_UNAVAILABLE").body(request_id), True
        else:
            self.audit.emit(row)
        text = json.dumps(result, separators=(",", ":"))
        return CallToolResult(content=[TextContent(type="text", text=text)], structured_content=result, is_error=is_error)


def create_server(settings: Settings, *, fixed_caller: str | None = None) -> ClaimsDataServer:
    """In-memory server for tests and local experiments: the caller identity is fixed."""
    return ClaimsDataServer(settings, fixed_caller=fixed_caller)


class UnauthenticatedAudit:
    """Outer ASGI layer: audits every 401 and replaces its body with {"error":"unauthenticated"} (SEC-07)."""

    def __init__(self, app: ASGIApp, server: ClaimsDataServer) -> None:
        self.app, self.server = app, server

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        holder: dict[str, str] = {}
        token = auth_failure.set(holder)
        status = {"code": 0}

        async def send_wrapper(message: Message) -> None:
            if message["type"] == "http.response.start":
                status["code"] = message["status"]
                if message["status"] == 401:
                    self._audit_refusal(holder.get("reason", "missing_token"))  # audit before responding (SEC-19)
                    body = b'{"error":"unauthenticated"}'
                    headers = [(k, v) for k, v in message.get("headers", []) if k.lower() not in (b"content-length", b"content-type")]
                    headers += [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())]
                    await send({**message, "headers": headers})
                    await send({"type": "http.response.body", "body": body})
                    return
            elif status["code"] == 401:
                return  # body already sent
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            auth_failure.reset(token)

    def _audit_refusal(self, reason: str) -> None:
        srv = self.server
        srv.conn.execute("BEGIN IMMEDIATE")
        try:
            row = srv.audit.insert({"ts": tools.iso(srv.cdm_settings.now()), "request_id": uuid.uuid4().hex[:16],
                                    "result_code": "UNAUTHENTICATED", "detail": reason})
            srv.conn.execute("COMMIT")
            srv.audit.emit(row)
        except AuditUnavailable:
            srv.conn.execute("ROLLBACK")


def create_http_app(settings: Settings) -> tuple[ASGIApp, ClaimsDataServer]:
    server = ClaimsDataServer(settings, http=True)

    @server.custom_route("/health", methods=["GET"])
    async def health(_: Request) -> JSONResponse:
        return JSONResponse({"status": "ok"})

    app = server.streamable_http_app(
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(allowed_hosts=settings.allowed_hosts, allowed_origins=settings.allowed_origins),
    )
    return UnauthenticatedAudit(app, server), server


def main() -> None:
    import uvicorn

    logging.basicConfig(level=logging.WARNING, format='{"level":"%(levelname)s","logger":"%(name)s","message":"%(message)s"}')
    app, _ = create_http_app(Settings.from_env())
    uvicorn.run(app, host="0.0.0.0", port=8000, log_level="warning", access_log=False, server_header=False)  # noqa: S104 (container)


if __name__ == "__main__":
    main()
