from __future__ import annotations

import json

from tickertape_mcp import cli


def test_client_config_is_generic_stdio_config(monkeypatch, capsys) -> None:
    monkeypatch.setattr(cli, "executable_path", lambda: "/usr/local/bin/tickertape-mcp")
    cli.print_client_config()
    result = json.loads(capsys.readouterr().out)
    assert result == {
        "mcpServers": {
            "tickertape": {
                "command": "/usr/local/bin/tickertape-mcp",
                "args": ["serve"],
            }
        }
    }
