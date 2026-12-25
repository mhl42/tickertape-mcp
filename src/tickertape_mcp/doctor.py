"""Human-readable local health check."""

from __future__ import annotations

import asyncio

from .reader import account_status


async def _doctor() -> None:
    status = await account_status()
    account = status["account"]
    username = f" (@{account['username']})" if account.get("username") else ""
    print(f"Telegram authorization: OK — {account['name']}{username}")
    print(f"Scope: {status['scope']}")
    print("MCP tools: no message writes or attachment downloads; reading a chat marks it read")


def main() -> int:
    try:
        asyncio.run(_doctor())
    except KeyboardInterrupt:
        print("Health check cancelled.")
        return 130
    except Exception as exc:
        print(f"Telegram authorization: FAILED — {exc}")
        return 1
    return 0
