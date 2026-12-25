# Changelog

## Unreleased

- Support Windows and Linux as local installations. Credentials are stored in
  Windows Credential Manager, or on Linux in a Secret Service keyring such as
  GNOME Keyring. macOS keeps using Keychain, with the same entries.
- Never fall back to a plaintext or file-based `keyring` backend automatically.
- Check that the credential store works before `setup` logs in to Telegram.

## 0.3.0

- Rename the project to Tickertape. The command and package are now
  `tickertape-mcp`. Credentials stored in Keychain under the earlier name are
  migrated automatically; MCP client configurations need the new command name.
- Mark messages as read when a client reads them. `telegram_read_messages` and
  `telegram_get_message_context` are no longer declared read-only to clients.
- Stop serving broadcast channels: they are not listed, cannot be opened, and
  are left out of search results.
- Stop returning messages with an auto-delete timer and self-destructing media.
- Add a self-hosted mode: `tickertape-mcp serve --http` serves the same read-only
  tools over Streamable HTTP for web, mobile, and other remote MCP clients.
- Protect the HTTP endpoint with a bearer access token
  (`TICKERTAPE_AUTH_TOKEN`).
- Add optional single-user OAuth sign-in for clients that cannot send a header
  (`TICKERTAPE_PUBLIC_URL`).
- Read Telegram credentials from `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, and
  `TELEGRAM_SESSION` when set, for hosts without a keychain.
- Add `tickertape-mcp setup --export-env` to create a separate session for a
  hosted server.
- Add a Dockerfile that runs the server as a non-root user.
- Add a `fly.toml` and steps for hosting on Fly.io.
- Document that Telegram's API terms may not allow use with AI assistants.
- Release under the MIT license.

## 0.2.0

- Make the server client-neutral and ship a standalone macOS executable.

## 0.1.0

- Initial read-only Telegram MCP server.
