# Changelog

## 0.3.0

- Add a self-hosted mode: `telegram-mcp serve --http` serves the same read-only
  tools over Streamable HTTP for web, mobile, and other remote MCP clients.
- Protect the HTTP endpoint with a bearer access token
  (`TELEGRAM_MCP_AUTH_TOKEN`).
- Add optional single-user OAuth sign-in for clients that cannot send a header
  (`TELEGRAM_MCP_PUBLIC_URL`).
- Read Telegram credentials from `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, and
  `TELEGRAM_SESSION` when set, for hosts without a keychain.
- Add `telegram-mcp setup --export-env` to create a separate session for a
  hosted server.
- Add a Dockerfile that runs the server as a non-root user.
- Add a `fly.toml` and a Fly.io deployment walkthrough.
- Release under the MIT license.

## 0.2.0

- Make the server client-neutral and ship a standalone macOS executable.

## 0.1.0

- Initial read-only Telegram MCP server.
