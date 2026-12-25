# Tickertape

Tickertape is an **unofficial**, read-only
[Model Context Protocol](https://modelcontextprotocol.io/) server for one
Telegram user account. It uses the Telegram API and is not affiliated with or
endorsed by Telegram. It lets MCP clients such as Claude, ChatGPT, Claude Code,
and Cursor list, read, and search the chats of your own account. It cannot
send, edit, or delete anything.

The name comes from the ticker tape machine, a telegraph receiver that prints
what arrives and cannot send.

It runs in two ways:

| Mode | Transport | Credentials live in | Use it for |
|---|---|---|---|
| [Local](#run-locally) | STDIO | Your system's credential store | Desktop clients on your macOS, Windows, or Linux computer |
| [Self-hosted](#self-host-for-remote-clients) | Streamable HTTP | Your host's secret store | Web, mobile, and any other remote client |

Both modes are for a single user: you run your own copy for your own account.

## Capabilities

- List private chats, groups, archived chats, and Saved Messages
- Read and paginate cloud message history
- Search globally or within one chat
- Read a message with its surrounding conversation context
- Return sender, reply, topic, reaction, edit, view, caption, and attachment metadata

The server does **not** send, edit, delete, forward, or react to messages, and
it does not download attachment contents. Existing Secret Chats are
device-specific and are not available to a newly authorized Telegram client.

Three rules follow from Telegram's API terms:

- **Reading marks messages as read.** When a client reads a chat, the messages
  it receives are marked read in Telegram, exactly as if you had opened the
  chat in a Telegram app: your unread counter clears and the sender sees the
  read receipt. Listing chats and searching do not mark anything.
- **Broadcast channels are not available.** They are not listed, cannot be
  opened, and their posts are left out of search results. Groups and
  supergroups are unaffected.
- **Self-destructing messages are not returned.** Messages with an auto-delete
  timer and self-destructing media are skipped, so no copy outlives them in
  your AI client. A chat with auto-delete switched on is therefore mostly
  invisible to the tools.

| Tool | Purpose |
|---|---|
| `telegram_account_status` | Verify authorization and show the account |
| `telegram_list_chats` | List chats, optionally filtered by name or username |
| `telegram_get_chat` | Get metadata for one chat |
| `telegram_read_messages` | Read messages from one chat, newest first, with paging. Marks them read |
| `telegram_search_messages` | Search message text globally or in one chat |
| `telegram_get_message_context` | Read one message with the messages around it. Marks them read |

The two tools that mark messages read are not declared read-only to the client,
so some clients ask for confirmation before each use.

## Before you start

You need your own Telegram API application. Create one at
[my.telegram.org](https://my.telegram.org) under **API development tools** and
note its API ID and API hash. Keep the API hash private; this project does not
ship one.

Also read [Telegram terms](#telegram-terms) first: Telegram restricts using its
data with AI, and that may cover what this server does.

Never paste the API hash, a login code, your 2FA password, or a session into an
AI chat. Setup asks for them in your terminal only.

## Run locally

Setup stores your credentials in the credential store of your system:

| System | Credential store | Install with |
|---|---|---|
| macOS | Keychain | [Executable](#macos) or [uv](#windows-and-linux) |
| Windows | Credential Manager | [uv](#windows-and-linux) |
| Linux desktop | Secret Service keyring, such as GNOME Keyring or KWallet | [uv](#windows-and-linux) |

The stores are tested automatically on all three systems, on Linux with GNOME
Keyring. KWallet has not been tested, and neither has a login to a real Telegram
account on Windows or Linux.

### macOS

The macOS executable is self-contained: no Python, `uv`, virtual environment, or
source code is needed. Release builds are for Apple Silicon.

1. Download the latest `tickertape-mcp-macos-*.zip` from
   [GitHub Releases](https://github.com/mhl42/tickertape-mcp/releases).
2. Extract `tickertape-mcp` and place it somewhere stable, such as
   `~/.local/bin/tickertape-mcp`.

Continue with [Authorize and connect](#authorize-and-connect).

### Windows and Linux

Install [uv](https://docs.astral.sh/uv/) and Git, then run:

```bash
uv tool install --python 3.12 git+https://github.com/mhl42/tickertape-mcp
```

If the `tickertape-mcp` command is not found afterwards, run
`uv tool update-shell` and open a new terminal.

Linux needs a running and unlocked Secret Service keyring, which GNOME and KDE
desktops normally provide. A server without a desktop session usually has none,
and neither does a container or WSL. There, setup stops before logging in. Create a session
with `tickertape-mcp setup --export-env` and supply the three `TELEGRAM_*`
variables it prints from a secret manager instead. Variables kept in an MCP
client's configuration file are stored in plain text, where any program or
backup that can read the file can take over your account.

### Authorize and connect

1. Authorize Telegram once:

   ```bash
   tickertape-mcp setup
   ```

2. Verify the connection:

   ```bash
   tickertape-mcp doctor
   ```

Then point your MCP client to the executable and pass `serve` as its only argument:

```json
{
  "mcpServers": {
    "tickertape": {
      "command": "/Users/you/.local/bin/tickertape-mcp",
      "args": ["serve"]
    }
  }
}
```

Run `tickertape-mcp config` to print this snippet with the current executable's
absolute path. Each MCP client has its own place for server configuration, but
the command and arguments are the same.

## Self-host for remote clients

Web and mobile MCP clients connect from the vendor's cloud, so they cannot start
a local binary. For those, run your own copy of the server in a container on a
host that gives you an HTTPS URL. The server holds one Telegram session and one
access token, both yours.

The steps below work on any container host. If you have no preference, follow
[Deploy on Fly.io](#deploy-on-flyio) instead of steps 1 to 4.

### 1. Build the image

```bash
git clone https://github.com/mhl42/tickertape-mcp.git
cd tickertape-mcp
docker build -t tickertape-mcp .
```

### 2. Create a separate Telegram session

Run the login on your own machine, not on the host:

```bash
docker run --rm -it tickertape-mcp tickertape-mcp setup --export-env
```

If you have a [local installation](#run-locally), version 0.3.0 or later, `tickertape-mcp setup
--export-env` does the same.

This logs in and prints `TELEGRAM_API_ID`, `TELEGRAM_API_HASH`, and
`TELEGRAM_SESSION` instead of storing them. Use a separate session for the
hosted server rather than copying the local one: Telegram can invalidate a
session that is used from two machines at once. The new session appears as its
own entry under **Settings > Devices** in Telegram, where you can revoke it.

### 3. Generate an access token

```bash
openssl rand -hex 32
```

This becomes `TICKERTAPE_AUTH_TOKEN`. The server refuses to start in HTTP mode
without it, or if it is shorter than 32 characters.

### 4. Deploy

Run the image on any container host and store the values as secrets there, not
in the image or a repository:

| Variable | Required | Purpose |
|---|---|---|
| `TELEGRAM_API_ID` | Yes | Telegram API application ID |
| `TELEGRAM_API_HASH` | Yes | Telegram API application hash |
| `TELEGRAM_SESSION` | Yes | Session printed by `setup --export-env` |
| `TICKERTAPE_AUTH_TOKEN` | Yes | Access token that protects the endpoint |
| `TICKERTAPE_PUBLIC_URL` | For OAuth | Public origin, such as `https://telegram.example.com` |
| `PORT` | No | Listening port, default `8000` |

The container needs no disk or database. The host must terminate TLS and serve
it on the standard HTTPS port 443.

To try it on your own machine first:

```bash
docker run --rm -p 8000:8000 \
  -e TELEGRAM_API_ID -e TELEGRAM_API_HASH -e TELEGRAM_SESSION \
  -e TICKERTAPE_AUTH_TOKEN \
  tickertape-mcp
curl http://localhost:8000/healthz
```

### Deploy on Fly.io

[Fly.io](https://fly.io) runs the container on a small virtual machine and gives
it an HTTPS address. The included [`fly.toml`](fly.toml) configures one
always-on machine with 256 MB of memory, which is billed while it runs; see
[Fly.io's pricing](https://fly.io/pricing/). These steps were checked
against Fly.io's documentation and CLI, but have not been run on Fly.io yet.

You need the [Fly CLI](https://fly.io/docs/flyctl/install/), a Fly.io account
(`fly auth signup`), Git, and [uv](https://docs.astral.sh/uv/). You do not need
Docker, because Fly.io can build the image.

1. Create the app without deploying it. Choose your own `<name>`; the address
   becomes `https://<name>.fly.dev`.

   ```bash
   git clone https://github.com/mhl42/tickertape-mcp.git
   cd tickertape-mcp
   fly launch --copy-config --no-deploy --ha=false --auto-stop=off --name <name>
   ```

2. Create a separate Telegram session on your own machine:

   ```bash
   uv run tickertape-mcp setup --export-env
   ```

3. Put the values in a file named `hosted.env` in the clone. Git ignores
   `*.env` files, and they are not copied into the image.

   ```text
   TELEGRAM_API_ID=<from setup>
   TELEGRAM_API_HASH=<from setup>
   TELEGRAM_SESSION=<from setup>
   TICKERTAPE_AUTH_TOKEN=<output of: openssl rand -hex 32>
   TICKERTAPE_PUBLIC_URL=https://<name>.fly.dev
   ```

   Leave out the last line if none of your clients needs OAuth sign-in. Keep a
   copy of the access token in your password manager: your clients need it.

4. Store the values as secrets, delete the file, and deploy:

   ```bash
   fly secrets import --stage < hosted.env
   rm hosted.env
   fly deploy --ha=false
   ```

5. Check that the server answers, then [connect your clients](#5-connect-your-clients)
   to `https://<name>.fly.dev/mcp`:

   ```bash
   curl https://<name>.fly.dev/healthz
   ```

**Keep the app at one machine.** Without `--ha=false`, Fly.io can create a second
one, and two machines would use the same Telegram session at once, which
Telegram can invalidate. Do not scale the app up.

To change the access token later, run
`fly secrets set TICKERTAPE_AUTH_TOKEN=<new token>`, which restarts the machine.
If the server runs out of memory, raise `memory` in `fly.toml` to `512mb` and
run `fly deploy --ha=false` again.

### 5. Connect your clients

The server URL is `https://<your-host>/mcp`. Clients authenticate in one of two
ways, and both can be used at the same time.

**Bearer token.** For clients that can send a request header. Send the access
token as `Authorization: Bearer <token>`. This always works and needs no further
configuration.

**OAuth sign-in.** For clients that only support OAuth. Set
`TICKERTAPE_PUBLIC_URL` to the exact public origin of the server, with no path.
The client then registers itself and opens an approval page in your browser,
where you paste the access token once. The page shows which client is asking
and where you will be sent; approve only connections you started yourself.

| Client | How to connect |
|---|---|
| claude.ai web, desktop, and mobile | Add a custom connector with the server URL. Choose **API key** and send it as **Authorization: Bearer**, or choose **OAuth**. |
| ChatGPT | Add the server URL as a custom connector and choose **OAuth**. Requires `TICKERTAPE_PUBLIC_URL`. |
| Claude Code | `claude mcp add --transport http telegram https://<your-host>/mcp --header "Authorization: Bearer <token>"` |
| Other clients | Configure a Streamable HTTP server with the URL and either the header or OAuth. |

OAuth follows the MCP authorization specification: OAuth 2.1 with PKCE, dynamic
client registration, and protected resource metadata. The flow is covered by the
test suite and has been exercised with the MCP SDK's OAuth client; vendor
products change their connector requirements over time, so if one does not
connect, please open an issue.

### Rotating and revoking

- **Change `TICKERTAPE_AUTH_TOKEN`** and restart to lock everyone out at once.
  This invalidates the bearer token, every OAuth client registration, and every
  OAuth token. Reconnect each client afterwards.
- **Revoke the Telegram session** under **Settings > Devices** to cut the server
  off from your account without touching your local installation.

### Endpoints

| Path | Access | Purpose |
|---|---|---|
| `/mcp` | Bearer token or OAuth token | Streamable HTTP MCP endpoint |
| `/healthz` | Public | Health check; returns `{"status": "ok"}` only |
| `/.well-known/oauth-protected-resource/mcp` | Public, OAuth only | Tells clients where to sign in |
| `/.well-known/oauth-authorization-server` | Public, OAuth only | OAuth server metadata |
| `/register`, `/authorize`, `/consent`, `/token` | Public, OAuth only | OAuth registration and sign-in |

Without `TICKERTAPE_PUBLIC_URL`, only the first two exist and every other
request is rejected with `401`.

## Security model

[SECURITY.md](SECURITY.md) describes the full security model: who you are
trusting, what the server enforces, how OAuth sign-in resists takeover, and the
known limitations. Read it before hosting this anywhere. In short:

- **The session is the account.** The tools are read-only, but Telegram
  authorizes the stored session as you, with no narrower scope. Anyone who
  steals it could act as your account. Locally it lives in your system's credential
  store under `io.github.mhl42.tickertape-mcp`; hosted, it lives in your host's secret store
  and the host can read it, so choose a host you trust with the whole account.
- **The access token guards the hosted endpoint.** Anyone who obtains it can
  read everything the tools expose. Generate it randomly, and keep it out of
  URLs, logs, and chats.
- **Your AI provider sees what the tools return.** Chat lists, messages, and
  search results are sent to the client you connect.
- **OAuth stores nothing.** Client registrations and tokens are signed with a
  key derived from the access token, so they survive restarts without a
  database. The trade-off is that a single OAuth token cannot be revoked on its
  own, and a stolen refresh token can keep renewing itself; changing the access
  token revokes all of them. Approve only sign-ins you started yourself.
- **One server, one account.** Nobody can attach their own Telegram account to
  your server. To serve a second person, run a second instance with their
  session and their own access token, and note that the host operator can read
  every hosted session.
- **Messages are untrusted input.** Anyone can send you a Telegram message
  containing instructions aimed at your AI client. The server tells clients not
  to follow instructions found in messages, but that is advice, not
  enforcement. Be careful when the same client also has tools that can send
  data elsewhere.

Local installations made under the project's earlier names
(`io.github.stbeyer.tickertape-mcp`, `io.github.stbeyer.telegram-mcp`, and
`com.openai.codex.telegram-mcp` in Keychain) are detected and migrated
automatically without another Telegram login.

## Telegram terms

This is an unofficial client built on the Telegram API. Your use of it is
subject to the [Telegram API Terms of Service](https://core.telegram.org/api/terms).
Telegram monitors accounts that log in through unofficial API clients and may
limit or ban accounts that break its terms, so use your own API application and
keep usage modest. This project is not affiliated with or endorsed by Telegram.

**AI use may not be allowed.** Section 1.5 of those terms prohibits using data
obtained from Telegram for the "development, enhancement or deployment of
artificial intelligence". Giving an AI assistant access to your chats may fall
under that, and nothing in this project changes it. Read the terms and decide
for yourself before you connect an account. This note is not legal advice.

## Commands

```text
tickertape-mcp setup               Authorize Telegram and store the session in the system credential store
tickertape-mcp setup --export-env  Create a separate session and print it for a hosted server
tickertape-mcp serve               Run the STDIO MCP server
tickertape-mcp serve --http        Run the authenticated HTTP MCP server (--host, --port)
tickertape-mcp doctor              Verify credentials and Telegram authorization
tickertape-mcp config              Print a generic STDIO client configuration snippet
```

## Development

Python 3.11 to 3.13 and [uv](https://docs.astral.sh/uv/) are needed to develop:

```bash
uv sync --no-editable --extra dev
.venv/bin/pytest
```

Tests use a fake credential store. To also test the real one, under service
names of their own that are removed afterwards:

```bash
TICKERTAPE_TEST_SYSTEM_STORE=1 .venv/bin/pytest tests/test_system_store.py
```

On a Linux machine without a desktop session, put `scripts/with-test-keyring.sh`
before `.venv/bin/pytest`.

Run the HTTP server from source:

```bash
TICKERTAPE_AUTH_TOKEN=$(openssl rand -hex 32) .venv/bin/tickertape-mcp serve --http
```

Build the standalone macOS executable on a Mac:

```bash
scripts/build-macos.sh
```

The build writes the executable to `dist/tickertape-mcp` and a distributable zip
to `release/`.

| Module | Responsibility |
|---|---|
| `server.py` | Tool definitions and the STDIO entry point |
| `reader.py` | Read-only Telegram operations |
| `keychain.py` | Credentials from the system credential store or environment variables |
| `setup.py` | Interactive Telegram login |
| `http_server.py` | HTTP transport and bearer-token authentication |
| `oauth.py` | Single-user OAuth authorization server |

Issues and pull requests are welcome. Changes must keep the tool surface
read-only.

## License

[MIT](LICENSE)
