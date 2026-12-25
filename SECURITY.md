# Security model

Tickertape holds a credential that grants full control of a Telegram account
and exposes a read-only view of that account to AI clients. This document says
what the project protects, what it leaves to you, and where its limits are.
Read it before hosting the server anywhere.

- [Reporting a vulnerability](#reporting-a-vulnerability)
- [Design in one paragraph](#design-in-one-paragraph)
- [Secrets](#secrets)
- [Who you are trusting](#who-you-are-trusting)
- [What the project enforces](#what-the-project-enforces)
- [What it does not protect against](#what-it-does-not-protect-against)
- [Local mode](#local-mode)
- [Hosted mode](#hosted-mode)
- [OAuth sign-in](#oauth-sign-in)
- [Known limitations](#known-limitations)
- [Serving more than one person](#serving-more-than-one-person)
- [Prompt injection](#prompt-injection)
- [Operator checklist](#operator-checklist)
- [If something leaks](#if-something-leaks)

## Reporting a vulnerability

Please report vulnerabilities privately through
[GitHub security advisories](https://github.com/stbeyer/tickertape-mcp/security/advisories/new)
rather than a public issue. Include the version, the mode (local or hosted),
and steps to reproduce. Never include a real session, API hash, or access token
in a report.

## Design in one paragraph

One running server serves one Telegram account for one person, its owner. The
account is fixed by the credentials the server was started with; no request can
change it or add another. The server exposes six tools that read; the only
thing they change in Telegram is the read state of the messages they return. Locally
it is a child process of the MCP client. Hosted, it is an HTTP endpoint where
every request must prove it comes from the owner, either with a shared access
token or with an OAuth token that the owner approved using that same access
token. The server stores nothing.

## Secrets

| Secret | What it grants | Where it lives |
|---|---|---|
| Telegram session | **Full control of the account**: reading, sending, deleting, changing settings | The system credential store locally (macOS Keychain, Windows Credential Manager, or a Linux Secret Service keyring); the host's secret store and the server's memory when hosted |
| Telegram API hash | Identifies your API application to Telegram | Same as the session |
| Access token (`TICKERTAPE_AUTH_TOKEN`) | Everything the tools can read. It also approves OAuth sign-ins and is the root of the OAuth signing key | The host's secret store, and each client configured with it |
| OAuth access and refresh tokens | Everything the tools can read, until they expire | The MCP client that signed in |

Telegram has no read-only session scope. The read-only guarantee comes from
this project's code and from nothing else: a stolen session is not limited by
it.

## Who you are trusting

| Party | What it can see or do |
|---|---|
| **The host operator** (cloud provider, or whoever administers the server) | Read the session and the access token from the secret store or the running process, and so take over the Telegram account. |
| **The MCP client and its vendor** (for example the company behind your AI assistant) | Holds the access token or OAuth tokens. Receives every chat list, message, and search result the tools return, and processes them under its own terms. |
| **Telegram** | Sees the hosted server as another logged-in device, from the host's IP address. Can limit or ban accounts that break its terms. |
| **People who can message you** | Control the text of messages your AI client will read. See [Prompt injection](#prompt-injection). |
| **Anyone on the internet** | Can reach the hosted URL, the health check and, when OAuth is on, the OAuth endpoints. Cannot read anything without the access token or a token approved with it. |

Using this project means message content leaves Telegram and reaches your AI
provider. That is its purpose, but it is a decision about other people's
messages as well as your own.

## What the project enforces

- **Read-only tool surface.** The tools call only Telegram methods that list
  dialogs, fetch messages, look up the account, chats, and senders, and mark
  messages as read. No tool sends, edits, deletes, forwards, reacts, or
  downloads attachment contents.
- **Reading is visible.** Messages returned by the two reading tools are marked
  read in Telegram, as they would be in any Telegram app, so the sender sees a
  read receipt. Those tools are not declared read-only to the client. Listing
  and searching mark nothing.
- **No broadcast channels.** Channels are not listed, cannot be opened, and are
  left out of search results.
- **No self-destructing content.** Messages with an auto-delete timer and
  self-destructing media are never returned, so the server does not create a
  copy that outlives them.
- **Bounded reads.** One call returns at most 100 messages or chats, and at
  most 50 messages on each side of a context lookup.
- **Credentials never travel through tools.** No tool accepts or returns the
  session, the API hash, or a token. Setup asks for login details in a terminal.
- **One account per server.** The account cannot be switched or supplemented at
  runtime.
- **Authentication on every hosted request.** The server refuses to start in
  HTTP mode without an access token of at least 32 characters.
- **No storage.** No messages, tokens, or client records are written to disk.

## What it does not protect against

- A compromised or dishonest host, MCP client, or AI provider.
- Theft of the session, the access token, or an OAuth token from wherever it is
  stored.
- You approving an OAuth sign-in that someone else started.
- An AI client that follows instructions hidden in a message.
- A weak access token. See [Known limitations](#known-limitations).
- Consequences on the Telegram side, such as an account being limited.

There is also no per-chat scoping: a client that is allowed in can read every
chat the account can.

## Local mode

- The server is a child process of the MCP client and speaks STDIO only. It
  opens no network listener.
- Credentials are stored under `io.github.stbeyer.tickertape-mcp` in the
  system's credential store, which encrypts them on disk. Tickertape never
  writes them to a file itself.
- The stores protect the session from other users and from someone who copies
  the disk. They differ in how far they protect it from other programs:

  | System | Store | Programs running as your user |
  |---|---|---|
  | macOS | Keychain | Can read the item if you allow them to; macOS asks for programs that did not create it |
  | Windows | Credential Manager | Can read it without a prompt while you are signed in |
  | Linux | Secret Service keyring | Can generally read it without a prompt while the keyring is unlocked |

  On Windows and Linux, treat any malicious program running as your user as
  able to take over the Telegram account.
- On Windows the credential is stored for this computer only and does not roam
  with a domain profile.
- A GNOME Keyring with an empty password is not encrypted. This can happen when
  automatic login is set up.
- Plaintext and file-based backends of the `keyring` library are never picked
  automatically, even when installed. If there is no system store, setup stops.
  A backend you choose yourself, through `PYTHON_KEYRING_BACKEND` or
  `keyringrc.cfg`, is used as configured.
- Credentials passed as `TELEGRAM_*` environment variables bypass the store.
  They are only as safe as the place they are set from.

## Hosted mode

- **Transport.** The server speaks plain HTTP and must sit behind a host or
  proxy that terminates TLS. Never expose it without TLS: tokens would travel
  in the clear.
- **Bearer authentication.** A request to `/mcp` must carry
  `Authorization: Bearer <access token>`. The comparison is constant-time.
- **Public surface.** `GET /healthz` is unauthenticated and returns only
  `{"status": "ok"}`. With OAuth off, every other request gets `401`. With
  OAuth on, the OAuth discovery, registration, and sign-in endpoints are public
  as the protocol requires.
- **Stateless.** Each request is independent; there are no server-side
  sessions to hijack or fix.
- **Process.** The container runs as a non-root user and needs no writable
  disk.
- **Logs.** The request log records methods, paths, query strings, and status
  codes. It never contains message content or the access token. With OAuth on,
  query strings include the signed sign-in request and the client's ID, neither
  of which grants access on its own.
- **Host header.** Host-header validation is off, because every request is
  authenticated and the public hostname is chosen by the deployer.
- **Rate limiting.** Only the OAuth approval page is throttled. The server does
  not otherwise limit request rates; use your host's controls if you want that.

## OAuth sign-in

OAuth exists so that clients which cannot send a header can still connect. It
is enabled only when `TICKERTAPE_PUBLIC_URL` is set, and the bearer header
keeps working beside it.

### How it works

1. The client discovers the endpoints and registers itself. Registration is
   open, as the MCP specification expects, and grants nothing by itself.
2. The client sends your browser to the server's approval page. The page shows
   the client's self-declared name and the address your browser will be sent
   to afterwards.
3. You paste the access token and approve. There is no cookie or login
   session: **every approval requires the access token again**.
4. The client exchanges the resulting code for an access token (valid one hour)
   and a refresh token (valid 30 days).

Client registrations, sign-in requests, codes, and tokens are JWTs signed with
HMAC-SHA256. Each carries a purpose field, so one kind cannot be used as
another. The signing key is derived from the access token.

### Can it be taken over by repeating the flow?

| Attempt | Outcome |
|---|---|
| A stranger connects their own client to your URL | They reach the approval page and stop there. They do not have the access token. |
| Guessing the access token on the approval page | After 10 failures within a minute the page refuses every attempt until those failures are more than a minute old. Infeasible against a random token. |
| Reusing a captured approval link | Valid for 10 minutes, but approving still needs the access token. |
| Replaying a captured authorization code | Refused. Codes are single-use, expire after five minutes, and can only be redeemed by the client that requested them, together with a secret that client never sends in the browser (PKCE, S256). |
| Changing the return address mid-flow | Refused. It must match an address the client registered, and the code is bound to it. |
| Registering a client with a dangerous return address | Refused. Addresses must use HTTPS, a loopback HTTP address, or an app-specific scheme; `javascript:`, `data:`, and similar are rejected. |
| Presenting a refresh token or client ID as an access token | Refused by the purpose check. |
| Forging a token | Requires the signing key, which requires the access token. |
| Embedding the approval page in another site | Blocked by `frame-ancestors 'none'` and `X-Frame-Options: DENY`. |

The remaining ways in are the ones listed next.

## Known limitations

These are accepted trade-offs of a server with no database. Know them before
you rely on it.

1. **Approval can be phished.** Anyone can register a client under any name,
   start a sign-in, and send you the link. If you paste the access token into
   that page, they get access. **Approve only sign-ins you started yourself**,
   and check the address shown on the page. Equally, a look-alike page on
   another domain could simply collect the token: enter it only on your own
   server's URL.
2. **A stolen refresh token keeps working.** Refresh tokens are re-issued on
   use and the previous one stays valid until it expires. Someone who copies a
   refresh token from a client can therefore renew access indefinitely, and the
   server cannot detect it. The only remedy is to change the access token.
3. **OAuth tokens cannot be revoked one at a time.** Changing the access token
   invalidates every client registration and every token at once. There is no
   way to disconnect a single client.
4. **A weak access token can be guessed offline.** Because registration is
   open, anyone can obtain a value signed with the key and test guesses for the
   access token on their own hardware, bypassing the approval page's throttle.
   A token from `openssl rand -hex 32` makes this infeasible. A 32-character
   phrase you made up may not. **Always generate the token randomly.**
5. **The throttle can be used against you.** Someone who keeps failing the
   approval page blocks new sign-ins for everyone, including you, for as long
   as they continue. Existing connections and the bearer header are unaffected.
6. **Single-use codes are remembered in memory only.** If the server restarts
   within a code's five-minute lifetime, that record is lost. PKCE still
   prevents a stolen code from being redeemed.

## Serving more than one person

One server is one Telegram account. Nobody can attach their own account to
your server, and anyone who holds your access token reads **your** chats, not
theirs.

To serve a second person, run a second instance of the same image with that
person's session, a different access token, and a different URL. The instances
share nothing at runtime. The API ID and hash may be shared; the session and
the access token must not be.

Whoever operates the host can read every hosted person's session, which is full
control of that person's Telegram account, not just read access. Offer this
only to people who accept that, and accept it yourself before using someone
else's host. Have each person run `tickertape-mcp setup --export-env` themselves
so that login codes and 2FA passwords never pass through the operator. Someone
who does not want to extend that trust should run their own copy.

This project is not a multi-tenant service and has no user accounts, per-user
storage, or web login for Telegram.

## Prompt injection

Message content is written by other people. A message can contain text that
tries to instruct your AI client, for example to search your chats for
something private and pass it to another tool. The server labels message
content as untrusted in its instructions to clients, which reduces the risk
but cannot remove it: that label is advice, not enforcement.

The risk grows with what else the client can do. A client that can read your
Telegram and also send email, post messages, or browse the web has a path from
a hostile message to your data leaving. Review tool calls before approving
them, and think about which other tools share a conversation with this one.

## Operator checklist

- Generate the access token with `openssl rand -hex 32`. Do not invent one.
- Keep all four secrets in the host's secret store, never in the image, a
  repository, or a URL.
- Serve only over HTTPS.
- Create a separate Telegram session for the hosted server with
  `tickertape-mcp setup --export-env`; do not copy the local one.
- Set `TICKERTAPE_PUBLIC_URL` only if a client needs OAuth. Leaving it unset
  removes the public OAuth endpoints.
- Enter the access token only on your own server's URL, and only for a sign-in
  you started.
- Check **Settings > Devices** in Telegram occasionally for sessions you do not
  recognize.
- Change the access token when a device or client that held it is lost,
  shared, or retired.

## If something leaks

1. **Session:** revoke it in Telegram under **Settings > Devices**, then run
   setup again. Assume the account was readable and writable in the meantime.
2. **Access token or any OAuth token:** set a new `TICKERTAPE_AUTH_TOKEN`,
   restart, and reconnect your clients. This invalidates everything issued
   under the old one.
3. **API hash:** it cannot be rotated for an existing application. Stop using
   that application and create a new one at <https://my.telegram.org>.
