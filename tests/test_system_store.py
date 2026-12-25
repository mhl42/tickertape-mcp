"""Round trip through the real credential store of this computer.

Opt in with TICKERTAPE_TEST_SYSTEM_STORE=1. It uses service names of its own
and removes what it wrote, so installed credentials are not touched.
"""

from __future__ import annotations

import os
import secrets
import subprocess
import sys

import pytest
from mcp.client.stdio import get_default_environment

from tickertape_mcp import keychain

pytestmark = pytest.mark.skipif(
    os.environ.get("TICKERTAPE_TEST_SYSTEM_STORE") != "1",
    reason="set TICKERTAPE_TEST_SYSTEM_STORE=1 to use the real credential store",
)

EXPECTED_BACKEND = {
    "darwin": "keyring.backends.macOS",
    "win32": "keyring.backends.Windows",
    "linux": "keyring.backends.SecretService",
}
# As long as a real Telethon session string.
SESSION = "1" + "A" * 352


@pytest.fixture
def service(monkeypatch):
    name = f"io.github.stbeyer.tickertape-mcp.test-{secrets.token_hex(4)}"
    legacy = f"{name}.legacy"
    monkeypatch.setattr(keychain, "SERVICE_NAME", name)
    monkeypatch.setattr(keychain, "LEGACY_SERVICE_NAMES", (legacy,))
    for env in keychain.ENV_NAMES.values():
        monkeypatch.delenv(env, raising=False)
    yield name
    store = keychain._store()
    for used in (name, legacy):
        for item in keychain.ENV_NAMES:
            if store.get_password(used, item) is not None:
                store.delete_password(used, item)


def test_uses_the_store_of_this_system() -> None:
    assert type(keychain._store()).__module__ == EXPECTED_BACKEND[sys.platform]


def test_credentials_round_trip_and_can_be_replaced(service) -> None:
    keychain.check_store()
    keychain.store_credentials(api_id=1, api_hash="old", session="old")
    keychain.store_credentials(api_id=123, api_hash="hash", session=SESSION)
    assert keychain.load_credentials() == keychain.TelegramCredentials(123, "hash", SESSION)


def test_missing_credentials_are_reported(service) -> None:
    with pytest.raises(keychain.CredentialError, match="api_id, api_hash, session"):
        keychain.load_credentials()


def test_credentials_of_earlier_names_are_migrated(service) -> None:
    store = keychain._store()
    for name, value in {"api_id": "123", "api_hash": "hash", "session": SESSION}.items():
        store.set_password(keychain.LEGACY_SERVICE_NAMES[0], name, value)
    expected = keychain.TelegramCredentials(123, "hash", SESSION)
    assert keychain.load_credentials() == expected
    assert store.get_password(service, "session") == SESSION


def test_server_started_by_an_mcp_client_can_read_the_store(service) -> None:
    """MCP clients pass a minimal environment, without the D-Bus address."""
    keychain.store_credentials(api_id=123, api_hash="hash", session=SESSION)
    code = (
        "import sys; from tickertape_mcp import keychain; "
        "keychain.SERVICE_NAME = sys.argv[1]; "
        "print(len(keychain.load_credentials().session))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code, service],
        env=get_default_environment(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == str(len(SESSION))
