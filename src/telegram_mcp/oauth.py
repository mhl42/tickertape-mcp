"""Single-user OAuth authorization server for the hosted HTTP mode.

Some MCP clients cannot send a static bearer token and only speak OAuth. This
provider lets them sign in without a second credential: the approval page asks
the owner for the same access token that protects the endpoint.

Nothing is stored. Client registrations, authorization codes and tokens are
JWTs signed with a key derived from the access token, so the server keeps
working across restarts on a host without a disk, and changing the access
token invalidates every registration and token at once.
"""

from __future__ import annotations

import hashlib
import hmac
import html
import json
import secrets
import time
from collections import deque
from typing import Any
from urllib.parse import urlencode, urlparse

import jwt
from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    RefreshToken,
    RegistrationError,
    TokenError,
    construct_redirect_uri,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from starlette.requests import Request
from starlette.responses import HTMLResponse, RedirectResponse, Response


CONSENT_PATH = "/consent"
ALGORITHM = "HS256"
CONSENT_TTL = 10 * 60
CODE_TTL = 5 * 60
ACCESS_TOKEN_TTL = 60 * 60
REFRESH_TOKEN_TTL = 30 * 24 * 60 * 60
MAX_CLIENT_METADATA_BYTES = 2048
MAX_FAILED_SIGN_INS = 10
FAILED_SIGN_IN_WINDOW = 60
STATIC_CLIENT_ID = "static-access-token"
LOOPBACK_HOSTS = {"localhost", "127.0.0.1", "::1"}
FORBIDDEN_REDIRECT_SCHEMES = {"javascript", "data", "vbscript", "file", "blob", "about"}
CLIENT_METADATA_FIELDS = {
    "redirect_uris",
    "token_endpoint_auth_method",
    "grant_types",
    "response_types",
    "client_name",
    "scope",
}
PAGE_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


class SignedAuthorizationCode(AuthorizationCode):
    jti: str


def _redirect_uri_allowed(uri: str) -> bool:
    parsed = urlparse(uri)
    scheme = parsed.scheme.lower()
    if not scheme or parsed.fragment or scheme in FORBIDDEN_REDIRECT_SCHEMES:
        return False
    if scheme == "http":
        # Plain HTTP is only safe when it never leaves the user's machine.
        return (parsed.hostname or "") in LOOPBACK_HOSTS
    return True


def _page(title: str, body: str, *, status: int = 200) -> HTMLResponse:
    document = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex">
<title>{html.escape(title)}</title>
<style>
  :root {{ color-scheme: light dark; }}
  body {{ font: 16px/1.5 system-ui, sans-serif; max-width: 30rem; margin: 12vh auto; padding: 0 1.25rem; }}
  h1 {{ font-size: 1.35rem; }}
  code {{ word-break: break-all; }}
  label {{ display: block; font-weight: 600; margin-top: 1.5rem; }}
  input {{ box-sizing: border-box; width: 100%; padding: .6rem; margin-top: .4rem; font: inherit; }}
  button {{ margin-top: 1rem; padding: .6rem 1.2rem; font: inherit; font-weight: 600; cursor: pointer; }}
  .error {{ color: #b3261e; font-weight: 600; }}
  .note {{ opacity: .75; font-size: .9rem; }}
</style>
</head>
<body>
<h1>{html.escape(title)}</h1>
{body}
</body>
</html>"""
    return HTMLResponse(document, status_code=status, headers=PAGE_HEADERS)


class SingleUserOAuthProvider:
    """Stateless OAuth 2.1 provider whose only user is the server's owner."""

    def __init__(self, *, access_token: str, public_url: str) -> None:
        self._access_token = access_token.encode()
        self._key = hmac.new(
            self._access_token, b"telegram-mcp oauth signing key v1", hashlib.sha256
        ).digest()
        self._issuer = public_url
        self._redeemed_codes: dict[str, float] = {}
        self._failed_sign_ins: deque[float] = deque()

    # -- signed values -----------------------------------------------------

    def _sign(self, use: str, claims: dict[str, Any], *, ttl: int | None = None) -> str:
        now = int(time.time())
        payload = {
            **claims,
            "use": use,
            "iss": self._issuer,
            "iat": now,
            "jti": secrets.token_urlsafe(16),
        }
        if ttl is not None:
            payload["exp"] = now + ttl
        return jwt.encode(payload, self._key, algorithm=ALGORITHM)

    def _verify(self, token: str, use: str) -> dict[str, Any] | None:
        try:
            claims = jwt.decode(
                token,
                self._key,
                algorithms=[ALGORITHM],
                issuer=self._issuer,
                # Only client registrations are allowed to live without an expiry.
                options={"require": ["iss", "iat", "jti", *([] if use == "client" else ["exp"])]},
            )
        except jwt.InvalidTokenError:
            return None
        # One key signs every kind of value; `use` stops a refresh token from
        # being presented as an access token, a code as a client ID, and so on.
        return claims if claims.get("use") == use else None

    @staticmethod
    def _fingerprint(client_id: str | None) -> str:
        return hashlib.sha256((client_id or "").encode()).hexdigest()

    def _client_secret(self, client_id: str) -> str:
        return hmac.new(self._key, b"client-secret:" + client_id.encode(), hashlib.sha256).hexdigest()

    # -- client registration ----------------------------------------------

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        redirect_uris = [str(uri) for uri in client_info.redirect_uris or []]
        if not redirect_uris:
            raise RegistrationError("invalid_redirect_uri", "At least one redirect URI is required")
        for uri in redirect_uris:
            if not _redirect_uri_allowed(uri):
                raise RegistrationError(
                    "invalid_redirect_uri",
                    f"Redirect URI {uri!r} must use HTTPS, a loopback HTTP address, or an app scheme",
                )

        metadata = client_info.model_dump(
            mode="json", include=CLIENT_METADATA_FIELDS, exclude_none=True
        )
        if len(json.dumps(metadata).encode()) > MAX_CLIENT_METADATA_BYTES:
            raise RegistrationError("invalid_client_metadata", "Client metadata is too large")

        # The registration endpoint returns this same object, so the client
        # receives an ID that carries its own signed registration.
        client_info.client_id = self._sign("client", {"meta": metadata})
        if client_info.client_secret is not None:
            client_info.client_secret = self._client_secret(client_info.client_id)

    async def get_client(self, client_id: str) -> OAuthClientInformationFull | None:
        claims = self._verify(client_id, "client")
        if claims is None:
            return None
        try:
            client = OAuthClientInformationFull.model_validate(
                {**claims["meta"], "client_id": client_id, "client_id_issued_at": claims["iat"]}
            )
        except (KeyError, TypeError, ValueError):
            return None
        if client.token_endpoint_auth_method != "none":
            client.client_secret = self._client_secret(client_id)
        return client

    # -- authorization -----------------------------------------------------

    async def authorize(self, client: OAuthClientInformationFull, params: AuthorizationParams) -> str:
        request = self._sign(
            "consent",
            {
                "cid": self._fingerprint(client.client_id),
                "client_name": (client.client_name or "An MCP client")[:80],
                "redirect_uri": str(params.redirect_uri),
                "explicit": params.redirect_uri_provided_explicitly,
                "challenge": params.code_challenge,
                "state": params.state,
                "scopes": params.scopes or [],
            },
            ttl=CONSENT_TTL,
        )
        return f"{self._issuer}{CONSENT_PATH}?{urlencode({'request': request})}"

    def _too_many_failures(self) -> bool:
        cutoff = time.monotonic() - FAILED_SIGN_IN_WINDOW
        while self._failed_sign_ins and self._failed_sign_ins[0] < cutoff:
            self._failed_sign_ins.popleft()
        return len(self._failed_sign_ins) >= MAX_FAILED_SIGN_INS

    def _consent_form(self, request: str, claims: dict[str, Any], *, error: str | None = None, status: int = 200) -> HTMLResponse:
        client_name = html.escape(claims["client_name"])
        redirect_uri = html.escape(claims["redirect_uri"])
        error_html = f'<p class="error">{html.escape(error)}</p>' if error else ""
        body = f"""<p><strong>{client_name}</strong> is asking for read-only access to the
Telegram chats served by this Telegram MCP server.</p>
<p>If you approve, you will be sent to:<br><code>{redirect_uri}</code></p>
<p class="note">Only continue if you started this connection yourself and recognize that address.</p>
{error_html}
<form method="post" action="{CONSENT_PATH}">
<input type="hidden" name="request" value="{html.escape(request)}">
<label for="access_token">Server access token</label>
<input id="access_token" name="access_token" type="password" autocomplete="off" required autofocus>
<button type="submit">Approve access</button>
</form>
<p class="note">This is the value of TELEGRAM_MCP_AUTH_TOKEN on the server. It is not your Telegram password or login code.</p>"""
        return _page("Authorize Telegram MCP", body, status=status)

    async def handle_consent(self, http_request: Request) -> Response:
        """Show the approval page and, once the owner proves who they are, issue a code."""
        if http_request.method == "POST":
            form = await http_request.form()
            request = form.get("request")
            presented = form.get("access_token")
        else:
            request = http_request.query_params.get("request")
            presented = None

        claims = self._verify(request, "consent") if isinstance(request, str) else None
        if claims is None or not isinstance(request, str):
            return _page(
                "Authorization request expired",
                "<p>This sign-in link is invalid or has expired. "
                "Start the connection again from your MCP client.</p>",
                status=400,
            )
        if http_request.method != "POST":
            return self._consent_form(request, claims)

        if self._too_many_failures():
            return self._consent_form(
                request, claims, error="Too many failed attempts. Wait a minute and try again.", status=429
            )
        if not isinstance(presented, str) or not hmac.compare_digest(
            presented.strip().encode(), self._access_token
        ):
            self._failed_sign_ins.append(time.monotonic())
            return self._consent_form(request, claims, error="That access token is not correct.", status=401)

        code = self._sign(
            "code",
            {key: claims[key] for key in ("cid", "redirect_uri", "explicit", "challenge", "scopes")},
            ttl=CODE_TTL,
        )
        return RedirectResponse(
            construct_redirect_uri(claims["redirect_uri"], code=code, state=claims["state"]),
            status_code=302,
            headers={"Cache-Control": "no-store"},
        )

    # -- token endpoint ----------------------------------------------------

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> SignedAuthorizationCode | None:
        claims = self._verify(authorization_code, "code")
        if claims is None or claims.get("cid") != self._fingerprint(client.client_id):
            return None
        if claims["jti"] in self._redeemed_codes:
            return None
        return SignedAuthorizationCode(
            code=authorization_code,
            jti=claims["jti"],
            scopes=claims["scopes"],
            expires_at=claims["exp"],
            client_id=client.client_id or "",
            code_challenge=claims["challenge"],
            redirect_uri=claims["redirect_uri"],
            redirect_uri_provided_explicitly=claims["explicit"],
        )

    def _issue_tokens(self, client: OAuthClientInformationFull, scopes: list[str]) -> OAuthToken:
        claims = {"cid": self._fingerprint(client.client_id), "scopes": scopes}
        return OAuthToken(
            access_token=self._sign("access", claims, ttl=ACCESS_TOKEN_TTL),
            token_type="Bearer",
            expires_in=ACCESS_TOKEN_TTL,
            refresh_token=self._sign("refresh", claims, ttl=REFRESH_TOKEN_TTL),
            scope=" ".join(scopes) or None,
        )

    async def exchange_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: SignedAuthorizationCode
    ) -> OAuthToken:
        now = time.time()
        self._redeemed_codes = {
            jti: expiry for jti, expiry in self._redeemed_codes.items() if expiry > now
        }
        if authorization_code.jti in self._redeemed_codes:
            raise TokenError("invalid_grant", "authorization code was already used")
        # Codes are single-use for as long as this process lives; PKCE protects
        # them if the server restarts inside their five-minute lifetime.
        self._redeemed_codes[authorization_code.jti] = authorization_code.expires_at
        return self._issue_tokens(client, authorization_code.scopes)

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> RefreshToken | None:
        claims = self._verify(refresh_token, "refresh")
        if claims is None or claims.get("cid") != self._fingerprint(client.client_id):
            return None
        return RefreshToken(
            token=refresh_token,
            client_id=client.client_id or "",
            scopes=claims["scopes"],
            expires_at=claims["exp"],
        )

    async def exchange_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: RefreshToken, scopes: list[str]
    ) -> OAuthToken:
        return self._issue_tokens(client, scopes)

    # -- resource server ---------------------------------------------------

    async def load_access_token(self, token: str) -> AccessToken | None:
        # Clients that can send a header keep using the access token directly.
        if hmac.compare_digest(token.encode(), self._access_token):
            return AccessToken(token=token, client_id=STATIC_CLIENT_ID, scopes=[])
        claims = self._verify(token, "access")
        if claims is None:
            return None
        return AccessToken(
            token=token,
            client_id=claims["cid"],
            scopes=claims["scopes"],
            expires_at=claims["exp"],
        )

    async def revoke_token(self, token: AccessToken | RefreshToken) -> None:
        # Revocation is not advertised: without storage the only way to revoke
        # is to change the access token, which invalidates everything.
        return None
