# Team decisions — agreed implementation baseline

This document removes design choices from the critical path. Follow these decisions unless the whole team agrees to a change and updates `INTERFACE.md` first.

## 1. Scope and stack

- Python 3.10+, FastAPI, plain JavaScript, HTML/CSS, and SQLite.
- The laptop is the server. Phones and one laptop-browser test client connect over the same LAN/hotspot.
- Protocol A: HTTP long polling. Protocol B: WebSocket.
- Additional feature 1: user registration and persistent message history.
- Additional feature 2: group chat.
- Use JSON for application messages in both protocols.
- Both protocols must independently support the complete core chat flow, including send, receive, and airplane-mode recovery. The user selects the protocol in the same UI; no server restart is required.

## 2. Architecture rules

- Member 1 owns the shared messaging service and WebSocket adapter.
- Member 2 owns the HTTP adapter, metrics and benchmarks.
- Member 3 owns all SQLite operations, authentication, sessions, direct conversations and group conversations.
- Member 4 owns the complete browser client and both browser protocol adapters.
- Both server adapters call Member 1's shared messaging service. Neither adapter writes messages directly to SQLite.
- Member 1 calls Member 3's storage functions; Member 1 must not write SQL.
- Member 4 calls the API; Member 4 must not implement server-side conversation or membership logic.
- `server/contracts.py` has one editor, Member 1. Shared documentation changes are announced to everyone.

## 3. Database design

Use one SQLite database at a path derived from the project directory, for example `data/messaging.sqlite3`. Create the directory automatically. Do not depend on the terminal's current working directory.

Tables:

- `users`: `id`, `username`, normalized/case-folded username key (unique), `password_hash`, `created_at`.
- `sessions`: `id`, `user_id`, `token_hash` (unique), `created_at`, `expires_at`.
- `conversations`: `id`, `kind` (`direct` or `group`), nullable `name`, nullable unique `direct_pair_key`, `created_by`, `created_at`.
- `conversation_members`: `conversation_id`, `user_id`, `joined_at`; composite primary key `(conversation_id, user_id)`.
- `messages`: global autoincrement `message_id`, `conversation_id`, `sender_id`, `client_message_id`, `text`, `created_at`; unique constraint `(sender_id, client_message_id)`.

Rules:

- Enable SQLite foreign keys on every connection. Use short transactions and a busy timeout; WAL mode is recommended.
- Open/close a connection per database operation. Do not share one SQLite connection across concurrent requests.
- Never hold a database transaction while waiting for a poll, notifying a socket, or sending a network response.
- `initialize_db()` creates tables/indexes automatically when the server starts. Member 3 implements it; Member 1 calls it from the FastAPI lifespan before the server accepts requests.
- One message row represents one conversation message. Do not create one copy per group member. The membership query determines who can see it.
- Direct conversations are unique per unordered pair of users. Reopening the same direct chat returns the existing conversation.
- Group membership is fixed after creation. No adding/removing members or group-admin system in this project.

## 4. Authentication and sessions

- Registration creates an account; the client then calls login. Do not silently create a session during registration.
- Usernames are trimmed, 3–32 characters, and unique case-insensitively. Passwords must be at least 8 characters.
- Hash passwords using the Python standard library: PBKDF2-HMAC-SHA256, a fresh random 16-byte salt, and 600,000 iterations. Store the algorithm/iteration count/salt/hash, never the plaintext password. Verify with constant-time comparison.
- Login generates a cryptographically random session token. Store only its SHA-256 hash in SQLite; send the raw token only in an HttpOnly cookie.
- Cookie name: `session`; `HttpOnly`, `SameSite=Lax`, `Path=/`, seven-day expiry. `Secure` is false for the local plain-HTTP LAN demo. This is a classroom LAN setup, not a production internet deployment.
- HTTP requests use the same-origin cookie. The browser's same-origin WebSocket connection automatically sends the cookie. Never put a session token in localStorage or a URL.
- Multiple devices may be logged into the same account at once; one login must not invalidate another device's session.
- `GET /api/me` restores the logged-in identity after page reload. `POST /api/logout` deletes only the current session and clears the cookie. `GET /api/users` returns other registered users for selecting direct/group chat participants.

## 5. Conversations and group behavior

- `GET /api/conversations` lists only conversations for the authenticated user.
- `POST /api/conversations/direct` accepts `recipient_id`; reject self-chat; return an existing direct conversation if one already exists.
- `POST /api/conversations/group` accepts `name` and `member_ids`. `member_ids` contains the other participants and excludes the creator; the server automatically adds the creator. Require at least two distinct other users, so every group has at least three members total.
- Reject nonexistent users, duplicate IDs, and attempts to create a group with invalid membership.
- Group messages are visible only to members. A nonmember cannot send to or synchronize messages from that group.
- Group messages never appear in one-to-one conversations because every message has exactly one conversation ID.

## 6. Message and reliability rules

- Client payload: `client_message_id` (UUID), `conversation_id` (positive integer), and `text` (1–4000 characters).
- The browser generates a UUID once for each new message and reuses the same UUID on every retry. On plain HTTP LAN pages, use `crypto.getRandomValues()` to build a UUID v4; do not rely only on `crypto.randomUUID()` and do not use `Math.random()`.
- The server derives `sender_id` from the session. Ignore/reject any client-supplied sender ID.
- Check that the sender belongs to the conversation. Save in a transaction. Commit before notifying or acknowledging.
- If `(sender_id, client_message_id)` already exists, return the original saved message. Do not insert another row or increment accepted-message throughput. A retry may trigger another harmless notification so a connected recipient checks its persisted stream.
- The browser deduplicates by server `message_id` before rendering. Render message text with `textContent`, not `innerHTML`, so quotes, braces, backslashes, Unicode and newlines remain literal and cannot become HTML.
- Do not advance the receive cursor from a send acknowledgement. Advance it only after processing an ordered synchronization batch.

## 7. Synchronization and notifications

- Use one global, per-user cursor over all conversations the user belongs to. The database `message_id` is globally increasing.
- `messages_after(user_id, after)` returns only authorized messages with `message_id > after`, ordered ascending. Gaps are normal because the global ID also includes messages in conversations the user cannot see.
- A new page/device starts at cursor `0` and loads full history. Keep the cursor in application memory for that page session; do not persist it in localStorage. A page reload replays history and the UI deduplicates it. This deliberately favors correctness and simple recovery over cursor persistence.
- After a message is committed, notify all current members of its conversation, including the sender. The sender's ack and later sync batch may both contain the same message; the UI deduplicates it.
- Member 1 implements a broadcast notification hub in `chat_service.py`. It must wake all waiters, not consume a single shared event. Expose a version snapshot and `wait_for_change(user_id, observed_version, timeout)` so HTTP polling can avoid missed wakeups.
- Race-safe long-poll sequence: read the user's notification version; query messages; if none, wait for a version change or timeout; query again; return the batch. This prevents a message arriving between the initial query and waiter registration from being missed.
- HTTP long-poll timeout: 5 seconds. On an empty timeout, the browser immediately starts another poll.
- WebSocket reconnect: reconnect automatically with bounded exponential backoff (e.g. 0.5, 1, 2, 4, then 8 seconds); immediately synchronize after the socket opens.
- Do not block the event loop while waiting for a client or network. Do not hold global/database locks while sending to sockets. One disconnected socket must not affect other clients.

## 8. Browser client contract

- One UI and one message store for both protocols. The UI owns the conversation list, selected conversation, deduplication set and per-user cursor.
- Both adapters expose the same conceptual methods: `connect({clientId, getCursor, onBatch, onStatus})`, `send(payload)`, and `disconnect()`.
- The HTTP adapter uses `POST /api/messages` and repeated `GET /api/messages?after=<id>&timeout=5`.
- The WebSocket adapter uses `/ws`, `send`, `sync`, `ack`, `batch`, and `changed` frames as specified in `INTERFACE.md`.
- On protocol switch: stop the old adapter, start the new adapter with the same in-memory cursor, and synchronize immediately. Do not maintain separate chat histories/cursors per protocol.
- Generate one `client_instance_id` per browser tab and keep it in `sessionStorage`; it is for metrics only, never authentication. Reuse it across protocol switches.
- HTTP sends/polls include `X-Client-ID`. WebSocket connects with `?client_id=<uuid>`. Derive `ws://` or `wss://` from the page's current protocol and hostname; never hardcode `localhost` in phone code.
- Use same-origin fetch credentials. Handle 401 by returning to login. The client should not require manual refresh/reopen to recover.

## 9. Metrics and disconnect behavior

At least two live metrics are required. Implement all three below if time permits:

1. Active unique client instances, split by WebSocket and HTTP if useful.
2. Newly accepted unique messages per second, using a rolling 10-second window.
3. Average server-observed message dispatch latency (database commit to first recipient batch being sent by the server).

Rules:

- Dashboard at `/metrics.html`; it polls `/api/metrics` every 1 second and updates without reloading.
- HTTP client activity is updated on every poll/send. HTTP long poll is 5 seconds; mark an HTTP client inactive after 10 seconds without activity.
- WebSocket connections are tracked on connect/disconnect. Track connection IDs per browser-tab ID so an old socket closing cannot unregister a newer reconnect. Run Uvicorn with ping interval and timeout of 5 seconds so abruptly disconnected phones are detected promptly.
- Count a browser tab once even if it switches protocols. Metrics use `client_instance_id`, not raw HTTP request count.
- Count only newly inserted messages in throughput. Duplicate retries do not increase it.
- For dispatch latency, use the server's monotonic clock: start at commit; stop when a batch containing the message is first sent to a recipient other than the sender. Record only the first recipient dispatch per message and discard pending timing entries after 60 seconds. Label it accurately as server-observed dispatch latency, not phone-render time.
- A metrics endpoint/dashboard must not require the user to be logged into chat. It exposes aggregate demo metrics only.

## 10. Performance evaluation plan

Use the three measurements in `benchmarks/README.md`: server-observed dispatch latency (HTTP vs WebSocket), unique-message throughput (HTTP vs WebSocket), and offline catch-up time (direct vs group). State the setup, payload size, client count, protocol, distance/network, sample count, results and interpretation. Use at least 10 samples per scenario; aim for 30 latency samples and 10 throughput/catch-up trials.

## 11. Explicitly out of scope

Do not add end-to-end encryption, UDP, P2P, native apps, typing indicators, read receipts, message editing/deletion, attachments, group membership management, push notifications, or elaborate visual effects. These are not needed for the chosen features and would endanger the six-day schedule.

## 12. Work habits

- Branch from the same baseline; one owner per implementation file; no direct pushes to `main`.
- Merge one PR at a time. Everyone then fetches and merges `origin/main` into their branch and reruns their tests.
- Each person makes meaningful commits from their own account throughout the project.
- Each member writes their own PDF bullets and must be able to explain the complete architecture, not only their files.
