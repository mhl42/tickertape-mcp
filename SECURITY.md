# Security

Telegram MCP handles a credential that grants full access to a Telegram
account. This document describes what the project protects, what it does not,
and how to report a problem.

## Reporting a vulnerability

Please report vulnerabilities privately through
[GitHub security advisories](https://github.com/stbeyer/telegram-mcp/security/advisories/new)
rather than a public issue. Include the version, the mode (local or hosted),
and steps to reproduce. Never include a real session, API hash, or access token
in a report.

## What is sensitive

| Secret | Grants | Where it lives |
|---|---|---|
| Telegram session | Full control of the Telegram account, not just reading | macOS Keychain locally; the host's secret store when hosted |
| Telegram API hash | Identifies your API application to Telegram | Same as the session |
| Access token (`TELEGRAM_MCP_AUTH_TOKEN`) | Everything the tools can read; also approves OAuth sign-ins and derives the OAuth signing key | The host's secret store and your MCP clients |

Telegram has no read-only session scope. The read-only guarantee comes from
this project's code, which exposes no tool that writes, and from nothing else.

## Local mode

- The server is a child process of the MCP client and speaks STDIO only. It
  opens no network listener.
- Credentials are stored in macOS Keychain and are never written to a file or
  accepted as a tool argument.

## Hosted mode

- Every request to `/mcp` must carry the access token or an OAuth access token
  issued by the server. The server refuses to start without an access token of
  at least 32 characters. Tokens are compared in constant time.
- The server must sit behind TLS. It does not terminate TLS itself.
- The host operator can read the session from the secret store and from the
  running process. Host it only where you would trust the operator with the
  account.
- The server stores nothing: no messages, no tokens, no database. Its request
  log records methods, paths, and status codes, not message content.

### OAuth design

OAuth exists so that clients which cannot send a header can still connect. It
is enabled only when `TELEGRAM_MCP_PUBLIC_URL` is set.

- The only user is the owner. The approval page asks for the access token, so
  OAuth adds no second credential and no account system.
- Client registration is open, as the MCP specification expects, but a
  registration grants nothing until the owner approves a sign-in. Redirect URIs
  must use HTTPS, a loopback HTTP address, or an app-specific scheme.
- The approval page shows the client's self-declared name and the address the
  browser will be sent to. A registered client can choose any name. **Approve
  only connections you started yourself**, and check the address.
- Authorization codes are bound to the client and to PKCE (S256), expire after
  five minutes, and are single-use while the process is running.
- Access tokens last one hour; refresh tokens last 30 days.
- After 10 failed approvals in a minute, the approval page refuses further
  attempts for the rest of that minute.

Known limitations, accepted to keep the server free of a database:

- Nothing is stored, so one OAuth token or client cannot be revoked on its own.
  Changing the access token invalidates every registration and token at once.
- Refresh tokens are re-issued on use but the previous one stays valid until it
  expires.
- If the process restarts within an authorization code's five-minute lifetime,
  the single-use record is lost. PKCE still prevents a stolen code from being
  redeemed without the client's verifier.

## Prompt injection

Message content is written by other people. A message can contain text that
tries to instruct your AI client, for example to search for something private
and pass it to another tool. The server labels message content as untrusted in
its instructions to clients, which reduces the risk but cannot remove it. Treat
any client that combines this server with tools that send data elsewhere
accordingly, and review tool calls before approving them.

## If something leaks

1. **Session:** revoke it in Telegram under **Settings > Devices**, then run
   setup again.
2. **Access token:** set a new `TELEGRAM_MCP_AUTH_TOKEN`, restart, and
   reconnect your clients.
3. **API hash:** it cannot be rotated for an existing application. Stop using
   that application and create a new one at <https://my.telegram.org>.
