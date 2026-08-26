from __future__ import annotations

import json

from telegram_mcp import cli


def test_client_config_is_generic_stdio_config(monkeypatch, capsys) -> None:
    monkeypatch.setattr(cli, "executable_path", lambda: "/usr/local/bin/telegram-mcp")
    cli.print_client_config()
    result = json.loads(capsys.readouterr().out)
    assert result == {
        "mcpServers": {
            "telegram": {
                "command": "/usr/local/bin/telegram-mcp",
                "args": ["serve"],
            }
        }
    }
