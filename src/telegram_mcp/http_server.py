"""Authenticated Streamable HTTP transport for a self-hosted, single-user server.

The STDIO transport is protected by being a local child process. An HTTP
endpoint is reachable by anyone who knows its URL, so every MCP request must
carry a shared bearer token.
"""

from __future__ import annotations

import hmac
import json
import os
from typing import Any, Awaitable, Callable, MutableMapping


TOKEN_ENV = "TELEGRAM_MCP_AUTH_TOKEN"
MIN_TOKEN_LENGTH = 32
HEALTH_PATH = "/healthz"
DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8000

Scope = MutableMapping[str, Any]
Message = MutableMapping[str, Any]
Receive = Callable[[], Awaitable[Message]]
Send = Callable[[Message], Awaitable[None]]
ASGIApp = Callable[[Scope, Receive, Send], Awaitable[None]]


class TokenError(RuntimeError):
    """Raised when the HTTP server has no usable bearer token."""


def load_token() -> str:
    token = os.environ.get(TOKEN_ENV, "").strip()
    if not token:
        raise TokenError(
            f"Refusing to serve over HTTP without authentication. Set {TOKEN_ENV} "
            "to a long random value, for example from `openssl rand -hex 32`."
        )
    if len(token) < MIN_TOKEN_LENGTH:
        raise TokenError(
            f"{TOKEN_ENV} must be at least {MIN_TOKEN_LENGTH} characters long."
        )
    return token


def default_port() -> int:
    raw = os.environ.get("PORT", "").strip()
    if not raw:
        return DEFAULT_PORT
    try:
        return int(raw)
    except ValueError as exc:
        raise ValueError(f"PORT must be an integer, got {raw!r}") from exc


async def _respond(send: Send, status: int, body: dict[str, Any], headers: list[tuple[bytes, bytes]] | None = None) -> None:
    payload = json.dumps(body).encode()
    await send(
        {
            "type": "http.response.start",
            "status": status,
            "headers": [
                (b"content-type", b"application/json"),
                (b"content-length", str(len(payload)).encode()),
                *(headers or []),
            ],
        }
    )
    await send({"type": "http.response.body", "body": payload})


class BearerAuthMiddleware:
    """Reject every HTTP request that lacks the expected bearer token.

    Only the health check is public, and it reveals nothing about the account.
    """

    def __init__(self, app: ASGIApp, token: str) -> None:
        self._app = app
        self._token = token.encode()

    def _authorized(self, scope: Scope) -> bool:
        for name, value in scope.get("headers", []):
            if name != b"authorization":
                continue
            scheme, _, credential = value.partition(b" ")
            if scheme.lower() != b"bearer":
                return False
            return hmac.compare_digest(credential.strip(), self._token)
        return False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            # Lifespan events must reach the MCP app; it serves no websockets.
            await self._app(scope, receive, send)
            return
        if scope["path"] == HEALTH_PATH and scope["method"] in {"GET", "HEAD"}:
            await _respond(send, 200, {"status": "ok"})
            return
        if not self._authorized(scope):
            await _respond(
                send,
                401,
                {"error": "unauthorized"},
                [(b"www-authenticate", b"Bearer")],
            )
            return
        await self._app(scope, receive, send)


def build_app(token: str) -> ASGIApp:
    from mcp.server.transport_security import TransportSecuritySettings

    from .server import mcp

    # Stateless JSON responses need no sticky sessions, so the server can sit
    # behind any proxy and be stopped and restarted between requests.
    mcp.settings.stateless_http = True
    mcp.settings.json_response = True
    # Host-header checks defend unauthenticated localhost servers against DNS
    # rebinding. Here every request needs the bearer token, and the public
    # hostname is chosen by whoever deploys the server.
    mcp.settings.transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=False
    )
    return BearerAuthMiddleware(mcp.streamable_http_app(), token)


def main(host: str = DEFAULT_HOST, port: int | None = None) -> int:
    import uvicorn

    try:
        token = load_token()
        resolved_port = port if port is not None else default_port()
    except (TokenError, ValueError) as exc:
        print(f"telegram-mcp: {exc}")
        return 2
    uvicorn.run(build_app(token), host=host, port=resolved_port, log_level="info")
    return 0
