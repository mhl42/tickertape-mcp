"""Single command-line interface for setup, serving, and diagnostics."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import __version__


def executable_path() -> str:
    resolved = shutil.which(sys.argv[0]) or sys.argv[0]
    return str(Path(resolved).expanduser().resolve())


def print_client_config() -> None:
    config = {
        "mcpServers": {
            "telegram": {
                "command": executable_path(),
                "args": ["serve"],
            }
        }
    }
    print(json.dumps(config, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="telegram-mcp",
        description="Read-only Telegram MCP server for macOS",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command")
    subparsers.add_parser("setup", help="authorize Telegram and store the session in Keychain")
    subparsers.add_parser("serve", help="run the STDIO MCP server")
    subparsers.add_parser("doctor", help="verify Keychain and Telegram authorization")
    subparsers.add_parser("config", help="print a generic MCP client configuration snippet")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "setup":
        from .setup import main as setup_main

        setup_main()
        return 0
    if args.command == "serve":
        from .server import main as server_main

        server_main()
        return 0
    if args.command == "doctor":
        from .doctor import main as doctor_main

        return doctor_main()
    if args.command == "config":
        print_client_config()
        return 0
    parser.print_help()
    return 0
