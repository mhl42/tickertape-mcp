from __future__ import annotations

import pytest
from starlette.testclient import TestClient

from tickertape_mcp import cli, http_server


TOKEN = "t" * http_server.MIN_TOKEN_LENGTH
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
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


@pytest.fixture(scope="module")
def client():
    # The MCP session manager can only be started once per process.
    with TestClient(http_server.build_app(TOKEN)) as test_client:
        yield test_client


def test_load_token_requires_a_value(monkeypatch) -> None:
    monkeypatch.delenv(http_server.TOKEN_ENV, raising=False)
    with pytest.raises(http_server.TokenError, match="without authentication"):
        http_server.load_token()


def test_load_token_rejects_short_values(monkeypatch) -> None:
    monkeypatch.setenv(http_server.TOKEN_ENV, "short")
    with pytest.raises(http_server.TokenError, match="at least"):
        http_server.load_token()


def test_load_token_returns_stripped_value(monkeypatch) -> None:
    monkeypatch.setenv(http_server.TOKEN_ENV, f"  {TOKEN}\n")
    assert http_server.load_token() == TOKEN


def test_serve_http_exits_without_a_token(monkeypatch, capsys) -> None:
    monkeypatch.delenv(http_server.TOKEN_ENV, raising=False)
    monkeypatch.setattr("sys.argv", ["tickertape-mcp", "serve", "--http"])
    assert cli.main() == 2
    assert http_server.TOKEN_ENV in capsys.readouterr().out


def test_host_and_port_require_http(monkeypatch) -> None:
    monkeypatch.setattr("sys.argv", ["tickertape-mcp", "serve", "--port", "9000"])
    with pytest.raises(SystemExit):
        cli.main()


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Authorization": f"Bearer {TOKEN}x"},
        {"Authorization": f"Bearer {TOKEN[:-1]}"},
        {"Authorization": f"Basic {TOKEN}"},
        {"Authorization": TOKEN},
        {"X-Api-Key": TOKEN},
    ],
)
def test_mcp_endpoint_rejects_missing_or_wrong_credentials(client, headers) -> None:
    response = client.post("/mcp", json=INITIALIZE, headers={**MCP_HEADERS, **headers})
    assert response.status_code == 401
    assert response.headers["www-authenticate"] == "Bearer"
    assert response.json() == {"error": "unauthorized"}


def test_unknown_paths_are_not_reachable_without_credentials(client) -> None:
    assert client.get("/").status_code == 401
    assert client.post(http_server.HEALTH_PATH).status_code == 401


def test_health_check_is_public_and_reveals_nothing(client) -> None:
    response = client.get(http_server.HEALTH_PATH)
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_authorized_client_can_initialize_and_list_tools(client) -> None:
    headers = {**MCP_HEADERS, "Authorization": f"Bearer {TOKEN}"}
    initialized = client.post("/mcp", json=INITIALIZE, headers=headers)
    assert initialized.status_code == 200
    assert initialized.json()["result"]["serverInfo"]["name"] == "Tickertape"

    listed = client.post(
        "/mcp",
        json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        headers=headers,
    )
    assert listed.status_code == 200
    names = {tool["name"] for tool in listed.json()["result"]["tools"]}
    assert "telegram_read_messages" in names
    assert all(name.startswith("telegram_") for name in names)


def test_authorized_request_accepts_a_public_host_header(client) -> None:
    headers = {
        **MCP_HEADERS,
        "Authorization": f"bearer {TOKEN}",
        "Host": "telegram.example.com",
    }
    assert client.post("/mcp", json=INITIALIZE, headers=headers).status_code == 200
