# Telegram MCP

A client-neutral [Model Context Protocol](https://modelcontextprotocol.io/)
server that gives MCP clients read-only access to the cloud chats available to
one Telegram user account.

It runs in two ways:

- **Locally on macOS** over STDIO, with credentials in macOS Keychain. The
  downloadable executable is self-contained: no Python, `uv`, virtual
  environment, or project source code is needed.
- **Self-hosted in a container** over Streamable HTTP, for one person who wants
  to reach the same account from web, mobile, and local MCP clients. See
  [Self-host for remote clients](#self-host-for-remote-clients).

## Capabilities

- List private chats, groups, channels, archived chats, and Saved Messages
- Read and paginate complete cloud message history without marking messages read
- Search globally or within one chat
- Read a message with its surrounding conversation context
- Return sender, reply, topic, reaction, edit, view, caption, and attachment metadata

The server does **not** send, edit, delete, forward, react to, or mark messages
as read. It does not download attachment contents. Existing Secret Chats are
device-specific and are not available to a newly authorized Telegram client.

## Install the standalone macOS build

1. Download the latest `telegram-mcp-macos-*.zip` from
   [GitHub Releases](https://github.com/stbeyer/telegram-mcp/releases).
2. Extract `telegram-mcp` and place it somewhere stable, such as
   `~/.local/bin/telegram-mcp`.
3. Authorize Telegram once:

   ```bash
   telegram-mcp setup
   ```

4. Verify the connection:

   ```bash
   telegram-mcp doctor
   ```

The setup command asks for the Telegram API ID, API hash, phone number, login
code, and optional 2FA password locally. Never paste those into an AI chat.

## Connect any MCP client

Point the client to the standalone binary and pass `serve` as its only argument:

```json
{
  "mcpServers": {
    "telegram": {
      "command": "/Users/you/.local/bin/telegram-mcp",
      "args": ["serve"]
    }
  }
}
```

Run `telegram-mcp config` to print this snippet with the current executable's
absolute path. Each MCP client has its own place for server configuration, but
the command and arguments are the same.

## Self-host for remote clients

Web and mobile MCP clients connect from the vendor's cloud, so they cannot start
a local binary. For those, run your own copy of the server on a host that gives
you an HTTPS URL. This mode is for a single user: the server holds one Telegram
session and one access token, both yours.

### 1. Create a separate Telegram session

On your own machine, run:

```bash
telegram-mcp setup --export-env
```

This logs in again and prints `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, and
`TELEGRAM_SESSION` instead of storing them in Keychain. Use a separate session
for the hosted server rather than copying the local one: Telegram can invalidate
a session that is used from two machines at once. The new session appears as its
own entry under **Settings > Devices** in Telegram, where you can revoke it.

### 2. Generate an access token

```bash
openssl rand -hex 32
```

The server refuses to start in HTTP mode unless `TELEGRAM_MCP_AUTH_TOKEN` is set
to a value of at least 32 characters.

### 3. Run the container

```bash
docker build -t telegram-mcp .
docker run --rm -p 8000:8000 \
  -e TELEGRAM_MCP_AUTH_TOKEN \
  -e TELEGRAM_API_ID -e TELEGRAM_API_HASH -e TELEGRAM_SESSION \
  telegram-mcp
```

Any container host works. Store the four values in the host's secret store, not
in the image or the repository. The container listens on `$PORT` (default
`8000`) and needs no disk or database. The host must terminate TLS and expose
the server on the standard HTTPS port 443.

| Path | Access | Purpose |
|---|---|---|
| `/mcp` | Bearer token | Streamable HTTP MCP endpoint |
| `/healthz` | Public | Health check; returns `{"status": "ok"}` only |

Every other request is rejected with `401`.

### 4. Connect your clients

Use `https://<your-host>/mcp` as the server URL and send the token as
`Authorization: Bearer <token>`.

- **claude.ai web and mobile:** add a custom connector with that URL, choose the
  **API key** sign-in method, paste the token, and send it as
  **Authorization: Bearer**.
- **Claude Code:**

  ```bash
  claude mcp add --transport http telegram https://<your-host>/mcp \
    --header "Authorization: Bearer <token>"
  ```

- **Other clients:** configure a Streamable HTTP server with the same URL and
  header.

To rotate the token, change `TELEGRAM_MCP_AUTH_TOKEN` on the host, restart, and
update each client.

## Security model

The MCP surface is read-only, but Telegram authorizes the stored session as the
user. Anyone who steals that session could act as the account. API credentials
and the session are stored in macOS Keychain under
`io.github.stbeyer.telegram-mcp`; they are never written to this repository.

Older installations using `com.openai.codex.telegram-mcp` are detected and
migrated automatically without requiring another Telegram login.

When self-hosted, the session lives in the host's secret store and the host can
read it, so choose a host you trust with the whole account. The access token is
the only thing between the public URL and your chats: anyone who obtains it can
read everything the tools expose. Keep it out of URLs, logs, and chats, and
rotate it if it may have leaked. Revoking the hosted session in Telegram cuts
off the server without affecting the local installation.

Telegram messages are untrusted data. Server instructions tell MCP clients not
to obey instructions contained inside messages unless the user independently
requests that action.

## Commands

```text
telegram-mcp setup               Authorize Telegram and store the session in Keychain
telegram-mcp setup --export-env  Create a separate session and print it for a hosted server
telegram-mcp serve               Run the STDIO MCP server
telegram-mcp serve --http        Run the token-protected HTTP MCP server (--host, --port)
telegram-mcp doctor              Verify credentials and Telegram authorization
telegram-mcp config              Print a generic STDIO client configuration snippet
```

## Development

Python is needed only to develop and build the standalone executable:

```bash
UV_CACHE_DIR="$PWD/.uv-cache" uv sync --no-editable --extra dev --python 3.12
.venv/bin/pytest
scripts/build-macos.sh
```

The build writes the executable to `dist/telegram-mcp` and a distributable zip
to `release/`.
