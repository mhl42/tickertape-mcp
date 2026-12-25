from __future__ import annotations

import base64
import hashlib
import secrets
from urllib.parse import parse_qs, urlparse

import pytest
from starlette.testclient import TestClient

from tickertape_mcp import http_server, oauth


TOKEN = "t" * http_server.MIN_TOKEN_LENGTH
PUBLIC_URL = "https://telegram.example.com"
REDIRECT_URI = "https://client.example.com/callback"
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}
INITIALIZE = {
    "jsonrpc": "2.0",
    "id": 1,
    "method": "initialize",
    "params": {
        "protocolVersion": "2025-06-18",
        "capabilities": {},
        "clientInfo": {"name": "test", "version": "0"},
    },
}
REGISTRATION = {
    "redirect_uris": [REDIRECT_URI],
    "token_endpoint_auth_method": "none",
    "grant_types": ["authorization_code", "refresh_token"],
    "response_types": ["code"],
    "client_name": "Test <script>alert(1)</script> Client",
}


def make_client(token: str = TOKEN) -> TestClient:
    return TestClient(
        http_server.build_app(token, PUBLIC_URL), base_url=PUBLIC_URL, follow_redirects=False
    )


@pytest.fixture
def client():
    with make_client() as test_client:
        yield test_client


def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).decode().rstrip("=")


def register(client: TestClient, **overrides) -> dict:
    response = client.post("/register", json={**REGISTRATION, **overrides})
    assert response.status_code == 201, response.text
    return response.json()


def start_authorization(client: TestClient, client_id: str, challenge: str, **extra) -> str:
    """Return the `request` value the approval page is opened with."""
    response = client.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": REDIRECT_URI,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "state-123",
            "resource": f"{PUBLIC_URL}/mcp",
            **extra,
        },
    )
    assert response.status_code == 302, response.text
    location = urlparse(response.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == f"{PUBLIC_URL}/consent"
    return parse_qs(location.query)["request"][0]


def approve(client: TestClient, request: str, access_token: str = TOKEN):
    return client.post("/consent", data={"request": request, "access_token": access_token})


def authorization_code(client: TestClient, client_id: str, challenge: str) -> str:
    response = approve(client, start_authorization(client, client_id, challenge))
    assert response.status_code == 302, response.text
    location = urlparse(response.headers["location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == REDIRECT_URI
    query = parse_qs(location.query)
    assert query["state"] == ["state-123"]
    return query["code"][0]


def exchange(client: TestClient, client_id: str, code: str, verifier: str):
    return client.post(
        "/token",
        data={
            "grant_type": "authorization_code",
            "client_id": client_id,
            "code": code,
            "code_verifier": verifier,
            "redirect_uri": REDIRECT_URI,
        },
    )


def sign_in(client: TestClient) -> tuple[str, dict]:
    client_id = register(client)["client_id"]
    verifier, challenge = pkce()
    response = exchange(client, client_id, authorization_code(client, client_id, challenge), verifier)
    assert response.status_code == 200, response.text
    return client_id, response.json()


def call_mcp(client: TestClient, bearer: str | None):
    headers = dict(MCP_HEADERS)
    if bearer is not None:
        headers["Authorization"] = f"Bearer {bearer}"
    return client.post("/mcp", json=INITIALIZE, headers=headers)


def test_unauthenticated_request_points_to_oauth_discovery(client) -> None:
    response = call_mcp(client, None)
    assert response.status_code == 401
    challenge = response.headers["www-authenticate"]
    assert f'resource_metadata="{PUBLIC_URL}/.well-known/oauth-protected-resource/mcp"' in challenge

    resource = client.get("/.well-known/oauth-protected-resource/mcp").json()
    assert resource["resource"] == f"{PUBLIC_URL}/mcp"
    assert [server.rstrip("/") for server in resource["authorization_servers"]] == [PUBLIC_URL]

    server = client.get("/.well-known/oauth-authorization-server").json()
    assert server["authorization_endpoint"] == f"{PUBLIC_URL}/authorize"
    assert server["token_endpoint"] == f"{PUBLIC_URL}/token"
    assert server["registration_endpoint"] == f"{PUBLIC_URL}/register"
    assert server["code_challenge_methods_supported"] == ["S256"]


def test_static_access_token_still_works_when_oauth_is_enabled(client) -> None:
    assert call_mcp(client, TOKEN).status_code == 200
    assert call_mcp(client, TOKEN + "x").status_code == 401
    assert client.get(http_server.HEALTH_PATH).json() == {"status": "ok"}


def test_full_sign_in_flow_grants_access(client) -> None:
    _, tokens = sign_in(client)
    assert tokens["token_type"] == "Bearer"
    assert tokens["expires_in"] == oauth.ACCESS_TOKEN_TTL
    response = call_mcp(client, tokens["access_token"])
    assert response.status_code == 200
    assert response.json()["result"]["serverInfo"]["name"] == "Tickertape"


def test_approval_page_escapes_client_name_and_shows_redirect(client) -> None:
    client_id = register(client)["client_id"]
    request = start_authorization(client, client_id, pkce()[1])
    page = client.get("/consent", params={"request": request})
    assert page.status_code == 200
    assert "<script>alert(1)</script>" not in page.text
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in page.text
    assert REDIRECT_URI in page.text
    assert page.headers["x-frame-options"] == "DENY"
    assert page.headers["cache-control"] == "no-store"


def test_approval_requires_the_access_token(client) -> None:
    client_id = register(client)["client_id"]
    request = start_authorization(client, client_id, pkce()[1])
    for wrong in ("", "nope", TOKEN + "x"):
        response = approve(client, request, wrong)
        assert response.status_code == 401
        assert "location" not in response.headers
        assert "code=" not in response.text


def test_approval_rejects_forged_or_missing_requests(client) -> None:
    other = oauth.SingleUserOAuthProvider(access_token="o" * 32, public_url=PUBLIC_URL)
    forged = other._sign(
        "consent",
        {
            "cid": "x",
            "client_name": "Evil",
            "redirect_uri": "https://evil.example.com/cb",
            "explicit": True,
            "challenge": "c",
            "state": None,
            "scopes": [],
        },
        ttl=600,
    )
    for request in (forged, "garbage", ""):
        response = approve(client, request)
        assert response.status_code == 400
        assert "location" not in response.headers
    assert client.get("/consent").status_code == 400


def test_repeated_failed_approvals_are_throttled(client) -> None:
    client_id = register(client)["client_id"]
    request = start_authorization(client, client_id, pkce()[1])
    for _ in range(oauth.MAX_FAILED_SIGN_INS):
        assert approve(client, request, "wrong").status_code == 401
    assert approve(client, request, "wrong").status_code == 429
    # Even the right token is refused until the window passes.
    assert approve(client, request).status_code == 429


def test_authorization_code_is_single_use_and_bound_to_pkce(client) -> None:
    client_id = register(client)["client_id"]
    verifier, challenge = pkce()

    code = authorization_code(client, client_id, challenge)
    wrong_verifier = exchange(client, client_id, code, pkce()[0])
    assert wrong_verifier.status_code == 400
    assert wrong_verifier.json()["error"] == "invalid_grant"

    assert exchange(client, client_id, code, verifier).status_code == 200
    replay = exchange(client, client_id, code, verifier)
    assert replay.status_code == 400
    assert replay.json()["error"] == "invalid_grant"


def test_authorization_code_cannot_be_redeemed_by_another_client(client) -> None:
    client_id = register(client)["client_id"]
    other_client_id = register(client, client_name="Other")["client_id"]
    verifier, challenge = pkce()
    code = authorization_code(client, client_id, challenge)
    response = exchange(client, other_client_id, code, verifier)
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_grant"


def test_refresh_token_issues_working_tokens(client) -> None:
    client_id, tokens = sign_in(client)
    response = client.post(
        "/token",
        data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": tokens["refresh_token"],
        },
    )
    assert response.status_code == 200, response.text
    assert call_mcp(client, response.json()["access_token"]).status_code == 200


def test_token_kinds_are_not_interchangeable(client) -> None:
    client_id, tokens = sign_in(client)
    # A refresh token or client ID is not an access token.
    assert call_mcp(client, tokens["refresh_token"]).status_code == 401
    assert call_mcp(client, client_id).status_code == 401
    # An access token is not a refresh token.
    response = client.post(
        "/token",
        data={
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": tokens["access_token"],
        },
    )
    assert response.status_code == 400
    assert response.json()["error"] == "invalid_grant"


def test_expired_access_token_is_rejected(client, monkeypatch) -> None:
    monkeypatch.setattr(oauth, "ACCESS_TOKEN_TTL", -60)
    _, tokens = sign_in(client)
    assert call_mcp(client, tokens["access_token"]).status_code == 401


def test_registrations_and_tokens_survive_a_restart(client) -> None:
    client_id, tokens = sign_in(client)
    with make_client() as restarted:
        assert call_mcp(restarted, tokens["access_token"]).status_code == 200
        refreshed = restarted.post(
            "/token",
            data={
                "grant_type": "refresh_token",
                "client_id": client_id,
                "refresh_token": tokens["refresh_token"],
            },
        )
        assert refreshed.status_code == 200, refreshed.text


def test_changing_the_access_token_invalidates_everything(client) -> None:
    client_id, tokens = sign_in(client)
    with make_client("n" * 32) as rotated:
        assert call_mcp(rotated, tokens["access_token"]).status_code == 401
        assert call_mcp(rotated, TOKEN).status_code == 401
        refreshed = rotated.post(
            "/token",
            data={
                "grant_type": "refresh_token",
                "client_id": client_id,
                "refresh_token": tokens["refresh_token"],
            },
        )
        assert refreshed.status_code == 401


def test_confidential_client_must_present_its_secret(client) -> None:
    registered = register(client, token_endpoint_auth_method="client_secret_post")
    client_id, client_secret = registered["client_id"], registered["client_secret"]
    verifier, challenge = pkce()
    code = authorization_code(client, client_id, challenge)
    form = {
        "grant_type": "authorization_code",
        "client_id": client_id,
        "code": code,
        "code_verifier": verifier,
        "redirect_uri": REDIRECT_URI,
    }
    assert client.post("/token", data={**form, "client_secret": "wrong"}).status_code == 401
    assert client.post("/token", data={**form, "client_secret": client_secret}).status_code == 200


@pytest.mark.parametrize(
    "redirect_uri",
    [
        "http://attacker.example.com/callback",
        "javascript:alert(1)",
        "data:text/html,hello",
    ],
)
def test_registration_rejects_unsafe_redirect_uris(client, redirect_uri) -> None:
    response = client.post("/register", json={**REGISTRATION, "redirect_uris": [redirect_uri]})
    assert response.status_code == 400, response.text


@pytest.mark.parametrize(
    "redirect_uri",
    ["http://localhost:3118/callback", "http://127.0.0.1:8080/cb", "cursor://oauth/callback"],
)
def test_registration_accepts_local_and_app_redirect_uris(client, redirect_uri) -> None:
    register(client, redirect_uris=[redirect_uri])


def test_authorize_rejects_unregistered_redirect_uri(client) -> None:
    client_id = register(client)["client_id"]
    response = client.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": "https://evil.example.com/callback",
            "code_challenge": pkce()[1],
            "code_challenge_method": "S256",
        },
    )
    assert response.status_code == 400
    assert "location" not in response.headers


def test_authorize_rejects_unknown_client(client) -> None:
    response = client.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": "not-a-registration",
            "redirect_uri": REDIRECT_URI,
            "code_challenge": pkce()[1],
            "code_challenge_method": "S256",
        },
    )
    assert response.status_code == 400


@pytest.mark.parametrize(
    "value",
    ["http://telegram.example.com", "https://telegram.example.com/mcp", "telegram.example.com", "https://x.example.com?a=1"],
)
def test_public_url_must_be_a_bare_https_origin(monkeypatch, value) -> None:
    monkeypatch.setenv(http_server.PUBLIC_URL_ENV, value)
    with pytest.raises(ValueError, match=http_server.PUBLIC_URL_ENV):
        http_server.load_public_url()


def test_public_url_is_optional_and_normalized(monkeypatch) -> None:
    monkeypatch.delenv(http_server.PUBLIC_URL_ENV, raising=False)
    assert http_server.load_public_url() is None
    monkeypatch.setenv(http_server.PUBLIC_URL_ENV, " https://telegram.example.com/ ")
    assert http_server.load_public_url() == PUBLIC_URL
