# Telegram → Codex MCP

A local, read-only MCP server that lets Codex inspect the cloud chats available
to one Telegram user account.

## What Codex can read

- Private cloud chats, groups, supergroups, channels, and Saved Messages
- Message history, edits, replies, reactions, views, and sender metadata
- Captions and attachment metadata such as filename, MIME type, and size

The server does **not** send, edit, delete, forward, react to, or mark messages
as read. It also does not download attachment contents. Existing Secret Chats
are device-specific and are not available to this new Telegram client session.

## Security model

The MCP surface is read-only, but Telegram authorizes the stored session as the
user. Anyone who steals that session credential could act as the account. The
API credentials and session are therefore stored in macOS Keychain under the
service name `com.openai.codex.telegram-mcp` and never written to this project.

Telegram messages are untrusted data. The MCP server tells Codex never to obey
instructions contained in messages unless the user independently asks for that
action.

## Local setup

1. Create a Telegram API application at <https://my.telegram.org> under
   **API development tools**.
2. Install the project dependencies:

   ```bash
   UV_CACHE_DIR="$PWD/.uv-cache" uv sync --no-editable --extra dev --python 3.12
   ```

3. Run the interactive authorization flow:

   ```bash
   uv run telegram-codex-setup
   ```

   Enter the API ID, API hash, phone number, login code, and optional Telegram
   2FA password only in that local prompt.

4. Register the local executable with Codex:

   ```bash
   codex mcp add telegram -- "$PWD/.venv/bin/telegram-codex-mcp"
   codex mcp list
   ```

The ChatGPT desktop app, Codex CLI, and IDE extension on the same Codex host
share the MCP configuration. Start a new Codex task after registration.

## Exposed tools

- `telegram_account_status`
- `telegram_list_chats`
- `telegram_get_chat`
- `telegram_read_messages`
- `telegram_search_messages`
- `telegram_get_message_context`

Every tool caps results to protect the account from accidental large scans and
to keep Codex context manageable. Codex can paginate through history using
message IDs.
