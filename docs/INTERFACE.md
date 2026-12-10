# Integration contract — exact API and protocol behavior

This file is the source of truth for routes, fields, authentication, synchronization and module handoffs. All four members must use the same contract. Do not change it unilaterally.

## 1. Common message model

Client-to-server message payload:

```json
{
  "client_message_id": "acbd720a-ec64-4fb5-a778-9c7fe919b53e",
  "conversation_id": 1,
  "text": "مرحبا\nHello"
}
```

Persisted message returned by the server:

```json
{
  "client_message_id": "acbd720a-ec64-4fb5-a778-9c7fe919b53e",
  "conversation_id": 1,
  "text": "مرحبا\nHello",
  "message_id": 12,
  "sender_id": 3,
  "created_at": "2026-12-06T14:00:00Z"
}
```

- `client_message_id`: UUID generated once by the sender and reused for every retry.
- `conversation_id`: positive integer identifying exactly one direct or group conversation.
- `text`: 1–4000 characters; preserve Unicode, quotes, backslashes, literal `\\n`/`\\t`, and actual newlines.
- `message_id`: server-generated, globally increasing SQLite integer ID.
- `sender_id`: server-derived from the authenticated session; never accepted from the client.
- `created_at`: server timestamp.

Pydantic validation lives in `server/contracts.py` (Member 1 is its sole editor). Use JSON serializers/parsers; never concatenate JSON strings manually.

## 2. Authentication endpoints — Member 3

All endpoints are same-origin and use the HttpOnly `session` cookie.

| Method and path | Request | Success response |
|---|---|---|
| `POST /api/register` | `{"username":"...","password":"..."}` | `201 {"user":{"id":1,"username":"..."}}`; creates account only |
| `POST /api/login` | Same credentials | `200 {"user":{"id":1,"username":"..."}}`; sets session cookie |
| `GET /api/me` | Cookie | `200 {"user":{"id":1,"username":"..."}}` |
| `POST /api/logout` | Cookie | `200 {"ok":true}`; deletes this session and clears cookie |
| `GET /api/users` | Cookie | `200 {"users":[{"id":2,"username":"..."}]}`; excludes current user |

- Unauthenticated protected requests return `401`.
- Wrong credentials return `401`; duplicate username returns `409`; invalid input returns `400` or `422` consistently.
- Passwords use PBKDF2-HMAC-SHA256 with random salt and 600,000 iterations. Store no plaintext password.
- Session token is random; only its SHA-256 hash is stored in SQLite. Cookie: HttpOnly, SameSite=Lax, Path=/, seven-day expiry; Secure=false for the local HTTP LAN demo.
- Multiple sessions per account are allowed. Logging in on a second device must not log out the first.
- `accounts.py` exposes `require_user_id(request)` for HTTP dependencies and `websocket_user_id(socket)` for WebSocket authentication.

## 3. Conversation endpoints — Member 3

| Method and path | Request | Success response |
|---|---|---|
| `GET /api/conversations` | Cookie | `200 {"conversations":[...]}` for current user only |
| `POST /api/conversations/direct` | `{"recipient_id":2}` | `200 {"conversation":{...}}`; returns existing pair chat or creates it |
| `POST /api/conversations/group` | `{"name":"Team","member_ids":[2,3]}` | `201 {"conversation":{...}}` |

Conversation object:

```json
{
  "conversation_id": 7,
  "kind": "group",
  "name": "Team",
  "member_ids": [1, 2, 3]
}
```

- `kind` is exactly `direct` or `group`.
- For a direct chat, `name` is the other participant's username.
- For a group, `name` is its group name.
- `member_ids` in a group-create request lists the other participants only; the server automatically adds the creator. At least two other distinct users are required (at least three members total).
- Reject self-direct-chat, duplicate/nonexistent group members and unauthorized access.
- Direct conversations are unique per unordered pair of users. Group membership is fixed after creation.
- `GET /api/conversations` only returns conversations the current user belongs to.

## 4. HTTP long-poll protocol — Member 2

### Send

`POST /api/messages`

Headers: session cookie and `X-Client-ID: <browser-tab-uuid>`.

Body: the common client message payload.

Success: `200` with the persisted message object. If the same sender retries the same `client_message_id`, return the original message; do not insert a duplicate.

### Receive/synchronize

`GET /api/messages?after=<message_id>&timeout=5`

Headers: session cookie and `X-Client-ID: <browser-tab-uuid>`.

Response:

```json
{"messages":[/* persisted message objects, ascending message_id */]}
```

- Return immediately if authorized new messages exist.
- Otherwise wait for a notification or up to 5 seconds, then query again and return an empty or populated batch.
- The browser immediately starts the next poll after an empty timeout.
- `after` is inclusive-exclusive: return only `message_id > after`.
- The server filters by conversation membership; never return another user's private conversations.
- The client uses the same global per-user cursor across direct and group chats.

## 5. WebSocket protocol — Member 1

Connect to `/ws?client_id=<browser-tab-uuid>` on the same host. The same-origin session cookie authenticates the socket. Reject unauthenticated sockets (close code 4401 or equivalent).

Client sends:

```json
{"type":"send","message":{"client_message_id":"...","conversation_id":1,"text":"Hello"}}
```

Server replies to sender:

```json
{"type":"ack","message":{"client_message_id":"...","conversation_id":1,"text":"Hello","message_id":12,"sender_id":3,"created_at":"..."}}
```

Client requests synchronization:

```json
{"type":"sync","after":11}
```

Server replies:

```json
{"type":"batch","messages":[/* ordered persisted message objects */]}
```

When a new message is committed in a conversation the user belongs to, server sends:

```json
{"type":"changed"}
```

The client then sends `sync` using its latest applied cursor. If a notification arrives while a sync is in progress, queue one more sync after the current batch. Do not run overlapping sync requests for one client. Each socket uses a per-connection send lock so `ack`, `batch`, and `changed` frames cannot race.

**Frame ordering:** the server does not guarantee that the sender's `ack` arrives before its own `changed` (the sender is a conversation member, so it is notified too). The client must treat them independently: dedupe by `message_id`, and never advance the cursor from an `ack`.

### 5.1 Errors, validation and close codes (added by Member 1, Day 1)

A rejected frame gets an `error` frame and the socket **stays open**:

```json
{"type":"error","code":403,"detail":"not a member","client_message_id":"..."}
```

- `code` mirrors the HTTP codes in section 10: `403` not a member of the conversation, `404` conversation does not exist, `422` malformed frame/field (bad JSON, unknown `type`, invalid UUID, empty or over-long `text`, negative `after`).
- `client_message_id` is present when the error answers a `send`, so the client can stop retrying that message (do not retry 403/404/422).
- Unauthenticated sockets are accepted and then closed with code `4401`; the client must go back to login and not reconnect.
- Storage (Member 3) signals bad conversations by raising `contracts.NotAMember` (403) or `contracts.ConversationNotFound` (404). Both adapters map them via `exc.status_code`.
- A frame that cannot be delivered within 10 seconds ends only that socket. The client reconnects and syncs.

On socket reconnect, synchronize immediately. The server must handle each socket independently; a slow or disconnected socket must not block other clients.

## 6. Shared service and storage handoff

Member 1 owns `server/chat_service.py`. Both HTTP and WebSocket adapters call the same service:

- `async send_message(sender_id, request) -> Message`: authorize, call storage, commit, record first-insert metrics, then notify all conversation members.
- `async sync_messages(user_id, after) -> MessageBatch`: return authorized ordered messages. Use `asyncio.to_thread` for synchronous SQLite operations so they do not block the event loop.
- `get_change_version(user_id) -> int`: snapshot the user's notification generation.
- `async wait_for_change(user_id, observed_version, timeout)`: wait until that generation changes or timeout; wake all waiters, not only one.

Member 3 owns `server/storage.py` and supplies these database operations:

- `initialize_db()`
- user create/lookup functions
- session create/lookup/delete functions
- `list_users(exclude_user_id)`
- `list_conversations(user_id)`
- `get_or_create_direct_conversation(user_id, recipient_id)`
- `create_group_conversation(creator_id, name, other_member_ids)`
- `get_conversation_members(conversation_id)` and `is_conversation_member(user_id, conversation_id)`
- `save_message(sender_id, request) -> (message, inserted)`
- `messages_after(user_id, after)`

`save_message` enforces membership and the unique `(sender_id, client_message_id)` constraint transactionally. The returned `inserted` flag is true only for the first insert. Member 1 increments accepted-message metrics only when `inserted` is true.

Member 1 must not write SQL. Member 2 must not duplicate message validation/storage. Member 4 calls the API and does not access SQLite. The FastAPI lifespan in `server/main.py` calls `storage.initialize_db()` before serving requests.

## 7. Notification race prevention

The HTTP long-poll sequence is mandatory:

1. Read `observed_version = get_change_version(user_id)`.
2. Query `sync_messages(user_id, after)`.
3. If the batch is nonempty, return it.
4. Otherwise `wait_for_change(user_id, observed_version, 5 seconds)`.
5. Query `sync_messages` again and return that batch (or empty on timeout).

A message can arrive after step 1, before step 4. The generation/version comparison makes the wait return immediately rather than losing the notification. A shared `asyncio.Event` that one waiter clears is not acceptable because it can starve other waiting clients.

After commit, notify every member of the conversation, including sender. A send acknowledgement and a later sync batch may both contain the same message; the browser deduplicates by `message_id`.

## 8. Cursor and client behavior — Member 4

- One global cursor per signed-in user, not one cursor per conversation.
- On a fresh page/device, start `after=0` to load full history. Keep the cursor in memory; do not persist it in localStorage. Refreshing replays history and UI deduplication removes repeats.
- Update cursor only after applying an ordered `batch`; never update it from `ack`.
- Maintain one shared message collection and route messages into UI logs by `conversation_id`.
- Both browser adapters expose the same methods: `connect({clientId, getCursor, onBatch, onStatus})`, `send(payload)`, `disconnect()`.
- Generate one `client_instance_id` per tab in `sessionStorage`. It is for metrics only, not authentication. Use it in `X-Client-ID` for HTTP and `client_id` query parameter for WebSocket.
- On protocol switch, disconnect the old adapter and connect the new adapter with the same cursor. The new adapter synchronizes immediately.
- Reconnect automatically with bounded exponential backoff. Do not require refresh, reopening the app or a manual button.
- Use `textContent` for message text. Preserve Unicode and newlines; do not use `innerHTML`.
- Derive WebSocket scheme/host from the current page (`ws` for `http`, `wss` for `https`). Never hardcode `localhost` in phone JavaScript.

## 9. Metrics contract — Member 2, with Member 1 hooks

`GET /api/metrics` returns aggregate demo metrics, without requiring chat login:

```json
{
  "active_clients": 4,
  "active_websocket_clients": 3,
  "active_http_clients": 1,
  "accepted_messages_per_second": 2.4,
  "average_dispatch_latency_ms": 18.7
}
```

- The dashboard at `/metrics.html` polls once per second and updates without reload.
- Active clients are unique browser-tab IDs across protocols, not raw HTTP requests. HTTP activity expires after 10 seconds without a poll/send; HTTP long polls time out after 5 seconds. WebSocket active connections are tracked on connect/disconnect; Uvicorn ping interval and timeout are both 5 seconds.
- Throughput counts newly inserted unique messages in the trailing 10-second window divided by 10. A duplicate retry does not count.

- Dispatch latency is measured using the server's monotonic clock, from database commit to the first batch containing the message being sent to a recipient whose poll or WebSocket sync was already waiting before the message was committed. Only the first eligible recipient dispatch per message is recorded. Dispatches where the receiver started waiting at or after the commit timestamp are excluded, including equal timestamps. Un-dispatched timing entries are pruned after 60 seconds. This is server-observed online dispatch latency, not the time the phone finishes rendering.
- Member 2 supplies metric hooks such as `register_websocket(client_id, connection_id)`, `unregister_websocket(client_id, connection_id)`, `touch_http_client(client_id)`, `record_message_accepted(message_id)`, `dispatch_clock()`, and `record_messages_dispatched(recipient_user_id, messages, receiver_ready_at)`. Member 1 calls the relevant hooks in WebSocket connect/disconnect/send/sync; Member 2 calls them in HTTP send/poll. Track a set of WebSocket connection IDs per browser-tab ID so an old socket closing cannot unregister a newer reconnect.
## 10. Error and concurrency rules

- `401`: missing/expired session; client returns to login.
- `403`: authenticated user is not a member of the requested conversation.
- `404`: conversation/user does not exist where appropriate.
- `409`: duplicate username or conflicting creation where appropriate.
- `422`: malformed request fields.
- Keep database transactions short. Do not wait for network I/O inside a transaction.
- Do not block the event loop with long waits or synchronous network operations.
- Two clients sending at once must both succeed. A silent connected client must not delay anyone. Joining a new client must not interrupt existing chats.
- A closed socket must be removed without affecting other sockets. Other clients continue sending and receiving.
