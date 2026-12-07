# CSEN 503 — Real-Time Client-Server Messaging

Four-person project starter for the CSEN 503 messaging-system project. The laptop runs a Python/FastAPI server; each team member's phone uses the same mobile-friendly browser client. The starter is a scaffold: the server page can run, but messaging, accounts, persistence, groups, and metrics still need implementation.

## Final team decisions

Read these before coding:

- [Team decisions and ownership](docs/TEAM_DECISIONS.md)
- [Six-day work plan, dependencies, handoffs and physical meetups](docs/WORK_PLAN.md)
- [Exact API and protocol contract](docs/INTERFACE.md)
- [Evaluation rehearsal checklist](docs/DEMO.md)
- [Performance measurement plan](benchmarks/README.md)

Treat these documents as the team's agreed baseline. Do not independently change routes, message fields, authentication, database contracts, cursor rules, or notification behavior. If a change is necessary, agree on it, update `docs/INTERFACE.md`, and tell all four members before implementing it.

## Requirements

- Python 3.10 or later
- Git and access to the shared GitHub repository
- A code editor and a modern browser
- Four phones for the main demonstration; a laptop browser is also used as an extra client during the concurrency test

No separate SQLite installation is needed; Python's `sqlite3` module is used. Password hashing uses Python's standard library, so no extra package is required for it.

## Run the starter

Open a terminal in this project directory.

```bash
python -m venv .venv
```

Activate the environment:

```bash
# Windows PowerShell
.\.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

Install dependencies and start the server:

```bash
python -m pip install -r requirements.txt
python -m uvicorn server.main:app --host 0.0.0.0 --port 8000 --ws-ping-interval 5 --ws-ping-timeout 5
```

Open `http://localhost:8000` on the laptop. Find the laptop's LAN IPv4 address and open `http://<laptop-LAN-IP>:8000` on each phone connected to the same Wi-Fi/hotspot. The metrics page will be at `http://<laptop-LAN-IP>:8000/metrics.html`.

If a phone cannot connect, check the laptop firewall and confirm that the Wi-Fi/hotspot does not enable client isolation. Do not use `localhost` on a phone: it refers to the phone itself. Keep the server bound to `0.0.0.0`.

The starter currently only shows a server check and local preview. The assigned members must implement the API contracts before the messaging evaluation works.

## Ownership — one owner per implementation file

| Member | Branch name | Files owned | Main responsibility |
|---|---|---|---|
| 1 | `member-1-websocket` | `server/main.py`, `server/chat_service.py`, `server/websocket_chat.py`, `server/contracts.py` | Startup wiring, shared send/sync/notification engine, WebSocket protocol, connection cleanup and concurrency |
| 2 | `member-2-http-metrics` | `server/http_chat.py`, `server/metrics.py`, `client/metrics.html`, `client/metrics.css`, `client/metrics.js`, `benchmarks/` | HTTP long polling, live metrics dashboard, performance measurements and results |
| 3 | `member-3-storage-groups` | `server/accounts.py`, `server/storage.py`, `server/groups.py` | Registration/login, sessions, SQLite, direct/group conversations, membership and persistent history |
| 4 | `member-4-client` | `client/index.html`, `client/styles.css`, `client/app.js`, `client/websocket-client.js`, `client/http-client.js` | Entire phone client, both browser adapters, automatic reconnect, chat list and message display |
| All four | Shared documents | `docs/TEAM_DECISIONS.md`, `docs/INTERFACE.md`, `docs/DEMO.md`, `README.md` | Read and follow the contracts; agree before changing them; each member writes their report bullets and understands the whole system |

`server/contracts.py` has one editor (Member 1) to avoid merge conflicts. Other members request changes rather than editing it independently. Member 1 must not implement database SQL; Member 3 owns that. Member 4 does not implement backend conversation routes; Member 3 owns `server/groups.py`.

**Coordination:** Member 2 creates the shared repository, coordinates the PR/merge queue and schedules integration checks. This does not transfer ownership of anyone else's code: each member remains responsible for reviewing and testing their own files. Follow [docs/WORK_PLAN.md](docs/WORK_PLAN.md) for the exact daily handoffs and deadlines.

Member 2 owns a separate `client/metrics.css` so the metrics dashboard does not need to edit Member 4's `client/styles.css`.

## Git workflow

1. One person creates the shared GitHub repository and pushes the unmodified starter as the baseline `main` commit.
2. Everyone clones that same repository and creates their assigned branch from the baseline.
3. Do not push directly to `main`. Open a pull request when a coherent part is ready.
4. Merge one pull request at a time. After each merge, everyone runs `git fetch origin` then `git merge origin/main` in their branch, resolves conflicts with the file owner, and retests their part.
5. Keep commits meaningful and use each member's own GitHub account. Do not squash away individual contributions.
6. Never commit `.venv/`, SQLite database files, `.env`, caches, or generated benchmark output that is not intentionally part of the report.

Suggested branch commands (replace the branch name as appropriate):

```bash
git switch -c member-1-websocket
```

## Non-negotiable integration rules

- Both protocols use the same shared message service, database, authorization, and per-user synchronization cursor.
- Save a message before notifying recipients.
- A client generates one UUID per outgoing message and reuses it for every retry.
- SQLite prevents duplicate inserts; the browser separately deduplicates display by `message_id`.
- The authenticated session determines `sender_id`; never trust a sender ID supplied by the browser.
- Every message belongs to exactly one `conversation_id`. Direct and group logs stay separate.
- The server checks conversation membership on send and sync.
- Reconnection is automatic. No refresh, reopen, or manual sync button may be required.
- Do not add unrequested features (read receipts, typing indicators, editing/deleting, attachments, E2E encryption, native apps, etc.). A usable responsive interface is enough; the rubric says visual styling is not graded.

## Six-day execution plan

See [docs/WORK_PLAN.md](docs/WORK_PLAN.md) for the specific owner-by-owner tasks, dependency handoffs, end-of-day finish lines, merge process, physical integration sessions, and contingency rules for Days 1–6.

## Submission/documentation reminder

Keep the README and the design PDF in the GitHub repository. The PDF is at most 3 pages, single-spaced, 11–12 pt, with headings and bullet points. V1 says the printed copy is no longer required. Each member must be able to locate and explain their code quickly and explain the full message lifecycle.
