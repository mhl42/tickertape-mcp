"""Authenticated Streamable HTTP transport for a self-hosted, single-user server.

The STDIO transport is protected by being a local child process. An HTTP
endpoint is reachable by anyone who knows its URL, so every MCP request must
be authenticated. Clients either send the access token as a bearer header or,
when the server knows its public URL, sign in through OAuth by presenting the
same token once on an approval page.
"""

from __future__ import annotations

import hmac
import json
import os
from typing import Any, Awaitable, Callable, MutableMapping
from urllib.parse import urlparse


TOKEN_ENV = "TICKERTAPE_AUTH_TOKEN"
PUBLIC_URL_ENV = "TICKERTAPE_PUBLIC_URL"
MIN_TOKEN_LENGTH = 32
HEALTH_PATH = "/healthz"
MCP_PATH = "/mcp"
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


def load_public_url() -> str | None:
    """Return the server's public origin, which switches on OAuth sign-in."""
    raw = os.environ.get(PUBLIC_URL_ENV, "").strip()
    if not raw:
        return None
    parsed = urlparse(raw)
    loopback = parsed.hostname in {"localhost", "127.0.0.1"}
    if parsed.scheme != "https" and not (parsed.scheme == "http" and loopback):
        raise ValueError(f"{PUBLIC_URL_ENV} must be an https:// URL, got {raw!r}")
    if not parsed.netloc or parsed.path.strip("/") or parsed.query or parsed.fragment:
        raise ValueError(
            f"{PUBLIC_URL_ENV} must be the bare origin, such as "
            f"https://telegram.example.com, got {raw!r}"
        )
    return f"{parsed.scheme}://{parsed.netloc}"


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

    Used when OAuth is off. Only the health check is public, and it reveals
    nothing about the account.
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
        public = scope["path"] == HEALTH_PATH and scope["method"] in {"GET", "HEAD"}
        if not public and not self._authorized(scope):
            await _respond(
                send,
                401,
                {"error": "unauthorized"},
                [(b"www-authenticate", b"Bearer")],
            )
            return
        await self._app(scope, receive, send)


def build_app(token: str, public_url: str | None = None) -> ASGIApp:
    from mcp.server.auth.settings import AuthSettings, ClientRegistrationOptions
    from mcp.server.transport_security import TransportSecuritySettings
    from starlette.requests import Request
    from starlette.responses import JSONResponse, Response

    from .server import create_server

    settings: dict[str, Any] = {
        # Stateless JSON responses need no sticky sessions, so the server can
        # sit behind any proxy and be stopped and restarted between requests.
        "stateless_http": True,
        "json_response": True,
        # Host-header checks defend unauthenticated localhost servers against
        # DNS rebinding. Here every request is authenticated, and the public
        # hostname is chosen by whoever deploys the server.
        "transport_security": TransportSecuritySettings(enable_dns_rebinding_protection=False),
    }
    provider = None
    if public_url is not None:
        from .oauth import SingleUserOAuthProvider

        provider = SingleUserOAuthProvider(access_token=token, public_url=public_url)
        settings["auth_server_provider"] = provider
        settings["auth"] = AuthSettings(
            issuer_url=public_url,
            resource_server_url=f"{public_url}{MCP_PATH}",
            client_registration_options=ClientRegistrationOptions(enabled=True),
        )

    mcp = create_server(streamable_http_path=MCP_PATH, **settings)

    @mcp.custom_route(HEALTH_PATH, methods=["GET"])
    async def health(request: Request) -> Response:
        return JSONResponse({"status": "ok"})

    if provider is None:
        return BearerAuthMiddleware(mcp.streamable_http_app(), token)

    from .oauth import CONSENT_PATH

    mcp.custom_route(CONSENT_PATH, methods=["GET", "POST"])(provider.handle_consent)
    # The SDK guards /mcp itself: it accepts the access token or an OAuth
    # token and answers everything else with a 401 that starts the sign-in.
    return mcp.streamable_http_app()


def main(host: str = DEFAULT_HOST, port: int | None = None) -> int:
    import uvicorn

    try:
        token = load_token()
        public_url = load_public_url()
        resolved_port = port if port is not None else default_port()
    except (TokenError, ValueError) as exc:
        print(f"tickertape-mcp: {exc}")
        return 2
    if public_url is None:
        print(f"tickertape-mcp: bearer token only; set {PUBLIC_URL_ENV} to also enable OAuth sign-in")
    else:
        print(f"tickertape-mcp: bearer token and OAuth sign-in enabled for {public_url}{MCP_PATH}")
    uvicorn.run(build_app(token, public_url), host=host, port=resolved_port, log_level="info")
    return 0
