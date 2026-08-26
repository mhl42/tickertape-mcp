# Telegram MCP for macOS

A local, client-neutral [Model Context Protocol](https://modelcontextprotocol.io/)
server that gives any STDIO-compatible MCP client read-only access to the cloud
chats available to one Telegram user account.

The downloadable macOS executable is self-contained. Users do not need Python,
`uv`, a virtual environment, or project source code.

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

## Security model

The MCP surface is read-only, but Telegram authorizes the stored session as the
user. Anyone who steals that session could act as the account. API credentials
and the session are stored in macOS Keychain under
`io.github.stbeyer.telegram-mcp`; they are never written to this repository.

Older installations using `com.openai.codex.telegram-mcp` are detected and
migrated automatically without requiring another Telegram login.

Telegram messages are untrusted data. Server instructions tell MCP clients not
to obey instructions contained inside messages unless the user independently
requests that action.

## Commands

```text
telegram-mcp setup    Authorize Telegram and store the session in Keychain
telegram-mcp serve    Run the STDIO MCP server
telegram-mcp doctor   Verify Keychain and Telegram authorization
telegram-mcp config   Print a generic MCP client configuration snippet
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
