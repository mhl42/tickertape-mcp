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
            "tickertape": {
                "command": executable_path(),
                "args": ["serve"],
            }
        }
    }
    print(json.dumps(config, indent=2))


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tickertape-mcp",
        description="Tickertape: an unofficial read-only MCP server for Telegram",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subparsers = parser.add_subparsers(dest="command")
    setup = subparsers.add_parser(
        "setup", help="authorize Telegram and store the session in the system credential store"
    )
    setup.add_argument(
        "--export-env",
        action="store_true",
        help="create a separate session for a hosted server and print it as "
        "environment variables instead of storing it",
    )
    serve = subparsers.add_parser("serve", help="run the MCP server (STDIO by default)")
    serve.add_argument(
        "--http",
        action="store_true",
        help="serve Streamable HTTP at /mcp, protected by TICKERTAPE_AUTH_TOKEN; "
        "set TICKERTAPE_PUBLIC_URL to also offer OAuth sign-in",
    )
    serve.add_argument("--host", default=None, help="HTTP bind address (default: 127.0.0.1)")
    serve.add_argument("--port", type=int, default=None, help="HTTP port (default: $PORT or 8000)")
    subparsers.add_parser("doctor", help="verify credentials and Telegram authorization")
    subparsers.add_parser("config", help="print a generic MCP client configuration snippet")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    if args.command == "setup":
        from .setup import main as setup_main

        setup_main(export_env=args.export_env)
        return 0
    if args.command == "serve":
        if args.http:
            from .http_server import DEFAULT_HOST, main as http_main

            return http_main(host=args.host or DEFAULT_HOST, port=args.port)
        if args.host is not None or args.port is not None:
            parser.error("--host and --port require --http")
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
