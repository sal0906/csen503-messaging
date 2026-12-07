# Six-day execution plan and team working rules

This is the team's day-by-day operating plan. Follow it to reduce coordination overhead. Day 1 is the day the team starts from the updated ZIP; Day 6 is the submission/evaluation deadline.

## 1. Who starts and coordinates

- **Member 2 is the repository and integration coordinator.** Member 2 creates the shared GitHub repository, pushes the updated ZIP contents as the baseline `main` commit, checks that all members have cloned it, schedules the merge order, and keeps the team aware of blockers. This is a coordination role, not ownership of other members' code.
- **Member 1 is the messaging integration owner.** Member 1 owns the shared message-service contract and ensures the HTTP and WebSocket adapters use the same messaging behavior.
- **Member 3 is the database and account integration owner.** Member 3 owns the schema, storage function contracts, authentication, sessions, and conversation membership.
- **Member 4 is the client integration owner.** Member 4 owns the single UI, both browser adapters, and end-to-end client behavior.
- All four members start in parallel after the baseline is pushed. Nobody waits for another member to finish their entire component before beginning independent work.

## 2. First setup — do this once, in this order

1. Member 2 creates an empty shared GitHub repository and extracts/pushes the contents of this updated starter ZIP as the first commit on `main`. Do not put the ZIP file itself inside the repository; push the extracted project folder contents.
2. Member 2 sends the repository URL to the other three members.
3. Everyone clones the same `main` commit and checks that the starter runs locally.
4. Everyone creates their own branch from that baseline:
   - Member 1: `member-1-websocket`
   - Member 2: `member-2-http-metrics`
   - Member 3: `member-3-storage-groups`
   - Member 4: `member-4-client`
5. Everyone creates their own `.venv`, installs `requirements.txt`, starts the server on `0.0.0.0:8000`, and opens the starter from their laptop. Do not commit `.venv`, database files, `.env`, caches, or `__pycache__`.
6. By the end of Day 1, every member must have a working local checkout and be able to explain their branch and owned files.

## 3. Dependency and handoff order

The dependency chain is:

**Member 3 (storage/auth contracts) → Member 1 (shared message service and WebSocket) → Member 2 (HTTP adapter using Member 1's service) → Member 4 (complete client using all APIs).**

There are two deliberate ways to work in parallel:

- Member 4 starts the UI with mock data on Day 1; do not wait for the backend to be finished.
- Member 2 creates the metrics-hook function stubs and HTTP route skeleton on Day 1; Member 1 can call those stable hooks while Member 2 fills in the dashboard and metric calculations.

### Required handoffs

| From | To | Handoff | Deadline |
|---|---|---|---|
| Member 3 | Members 1 and 4 | Frozen SQLite schema, storage function signatures, auth and conversation endpoint request/response shapes | Day 1 end |
| Member 1 | Members 2 and 4 | Frozen message model, shared service signatures, WebSocket frame types and behavior | Day 1 end |
| Member 2 | Member 1 | Metrics hook names/signatures and HTTP route contract (stubs are enough initially) | Day 1 end |
| Member 3 | Member 4 | Working registration/login/session and direct-conversation endpoints | Day 2 end |
| Member 1 | Member 2 | Working shared `send_message`, `sync_messages`, and notification/version-wait functions | Day 2 midday |
| Member 1 | Member 4 | Working WebSocket send/sync/notification behavior | Day 2 end |
| Member 2 | Member 4 | Working HTTP send/long-poll behavior | Day 2 end |
| Member 3 | Members 1 and 4 | Working group creation, membership-check and group-list operations | Day 3 end |

A handoff means the named functions/routes and JSON fields work as documented, not merely that a file exists. If a handoff is at risk, tell the dependent member immediately and provide a temporary stub or mock response rather than leaving them blocked.

## 4. Daily working rules

- Hold a **10–15 minute online check-in every day**. Each person reports: completed since last check-in, next deliverable, and blocker. Avoid long architecture debates; the decisions are already in `TEAM_DECISIONS.md` and `INTERFACE.md`.
- Each member works only in their assigned implementation files. Ask the owner before changing another member's file.
- Commit small, meaningful changes at least once per working day. Use your own GitHub account.
- Open a PR when a coherent increment is testable. Member 2 schedules merges one PR at a time; the relevant file owner reviews it. The coordinator must not merge code that the owner has not checked.
- After each merge, everyone runs `git fetch origin` and merges `origin/main` into their own branch, then reruns their own tests.
- Keep `main` runnable. Do not merge half-working changes just to show activity.
- If blocked for more than 30 minutes by another component, contact that owner and use a mock/stub while the interface is clarified.
- Do not add features outside the agreed scope. Reliability, the two chosen additional features, evaluation tests and documentation take priority over visual polish.

## 5. Day-by-day plan and individual finish lines

### Day 1 — Baseline, contracts and parallel starts

**Member 2 — repo coordinator / HTTP / metrics**
- Create the GitHub repository and push the updated starter as the baseline.
- Ensure all members clone, branch, install dependencies and run the starter.
- Add/confirm HTTP route and metrics-hook stubs; document the metric hook signatures.
- Establish the PR/merge queue.

**Member 3 — database and auth foundation**
- Freeze the schema in `TEAM_DECISIONS.md` and the storage signatures in `INTERFACE.md`.
- Implement or stub `initialize_db`, connection helper, user/session functions, and conversation/message storage function signatures.
- Confirm registration, login, `/api/me`, `/api/logout`, `/api/users`, and conversation endpoint shapes.

**Member 1 — shared messaging and WebSocket foundation**
- Freeze the message model and WebSocket frame formats in `INTERFACE.md` / `contracts.py`.
- Define the shared service signatures and the notification-version mechanism.
- Create the service and WebSocket skeletons against Member 3's storage signatures and Member 2's metric hooks.

**Member 4 — client foundation**
- Build the basic mobile layout using mock users/conversations/messages.
- Define the common adapter interface used by both HTTP and WebSocket.
- Build login/register, conversation-list and chat-screen structure without waiting for live APIs.

**Day 1 team finish line:** one baseline commit; all four branches created; every member can run the starter; database, API, message, WebSocket and metrics contracts are frozen and documented. No one should still be debating endpoint names or message fields after today.

### Day 2 — First complete direct-message vertical slice

**Member 3**
- Finish database initialization, registration, login, password hashing, session cookies and logout/session lookup.
- Finish direct-conversation creation/listing and user listing.
- Finish persistent message insert and ordered history retrieval, including duplicate protection.

**Member 1**
- Finish shared `send_message` and `sync_messages` using Member 3's storage functions; no SQL in Member 1's files.
- Finish broadcast-safe notifications/version waiting.
- Finish WebSocket authentication, send, acknowledgement, sync, changed notification and disconnect cleanup.
- Wire database initialization into FastAPI startup.

**Member 2**
- Finish HTTP send and long-poll receive by calling Member 1's shared service.
- Implement the metrics hooks used by Member 1. The dashboard can remain basic today.
- Test the race-safe long-poll sequence and multiple simultaneous waiters.

**Member 4**
- Connect registration/login and direct conversation list to Member 3's API.
- Connect the WebSocket adapter and then the HTTP adapter.
- Implement sending, receiving, message rendering and protocol switching through one shared message store.

**Day 2 team finish line:** two physical devices can log in and exchange direct messages using HTTP and WebSocket; messages are stored and survive a server restart. If the two protocols are not both working by the end of Day 2, stop nonessential work and pair the dependent owners until they are.

### Day 3 — Reliability, concurrency and first full-device integration

**Member 1**
- Verify concurrent sends, multiple sockets, independent recipient notifications, silent-client isolation and abrupt socket cleanup.
- Ensure a socket failure never blocks other clients.

**Member 2**
- Verify long-poll wakeups with multiple waiters and no missed-notification race.
- Finish the live active-client and accepted-messages-per-second metrics.
- Verify HTTP client expiry and WebSocket connect/disconnect accounting.

**Member 3**
- Verify second-device history and server-restart persistence.
- Finish group database operations, group creation endpoint and membership authorization by end of day.

**Member 4**
- Finish automatic reconnect/backoff for both protocols.
- Implement cursor handling, batch processing, frontend deduplication and special-character/multiline preservation.
- Test switching between conversations without mixing their logs.

**Day 3 team finish line:** all four phones can connect simultaneously; a fifth laptop-browser client can join; simultaneous sends work; airplane-mode recovery works for direct messages without refreshing; no loss or duplicates; special characters remain exact; server survives a disconnected client.

**Physical meetup 1 — required:** all four members meet with the actual server laptop and all four phones on the intended Wi-Fi/hotspot. Test LAN access, firewall and hotspot client isolation. Also join a fifth client from the laptop browser. Do not postpone this first real-device test until the final day.

### Day 4 — Group chat and complete metrics

**Member 3**
- Finish group creation/listing and enforce at least three total members, including the creator.
- Verify nonmembers cannot send to or retrieve group messages.

**Member 1**
- Ensure group messages use the same send/store/sync/notification path as direct messages.
- Verify all current group members are notified after commit.

**Member 2**
- Finish dashboard presentation and verify at least two metrics update live without reload.
- Verify counts across HTTP and WebSocket clients and duplicate retries.

**Member 4**
- Finish group creation UI and group conversation view.
- Verify group/direct logs are isolated.
- Verify an offline group member automatically receives every missed group message exactly once.

**Day 4 team finish line:** all three group-chat rubric checks pass; the metrics dashboard works live; the complete client works in both protocol modes. No new feature work after this milestone unless a required rubric item is missing.

### Day 5 — Benchmarks, documentation and full rehearsal

**Member 1**
- Verify and document WebSocket protocol message types, fields, connection behavior and shared messaging design.
- Help debug any remaining reliability issue; no architectural refactor.

**Member 2**
- Run the three performance measurements, record raw data and prepare the result table/chart.
- Assemble the three-page PDF and update the README run instructions.
- Coordinate the final rehearsal and confirm the repository is clean and runnable.

**Member 3**
- Write the PDF bullets for registration/persistent storage and group chat: what each feature does, how it works, main design decisions and limitations.
- Verify password hashing, second-device history, restart persistence and group authorization.

**Member 4**
- Write the PDF bullets for client behavior and protocol use; verify mobile usability, both adapters and automatic recovery.
- Lead the five-minute demo sequence and make sure all phones are ready.

**Day 5 team finish line:** three measurements have real results and documented methods; PDF is at most three pages, 11–12 pt, single-spaced and bullet-organized; README and PDF are in the repository; all four members complete one full evaluation rehearsal.

**Physical meetup 2 — required:** repeat the full rehearsal using the exact laptop, phones, hotspot/Wi-Fi, browser and server settings intended for evaluation. Set every phone's screen timeout to at least 10 minutes. Confirm the network does not isolate clients.

### Day 6 — Freeze, final verification and submission

**All members**
- Do not add features or redesign the architecture.
- Run the complete `docs/DEMO.md` checklist against the final merged `main`.
- Fix only blocking bugs and rerun the affected tests.
- Verify all four members have meaningful commits from their own accounts.
- Each member rehearses a concise explanation of their code and the complete message lifecycle.

**Member 2**
- Confirm the final `main` commit is the one being submitted/evaluated.
- Verify README, PDF, requirements, folder structure and run instructions.
- Announce the final commit hash to everyone; no uncoordinated pushes after the freeze.

**Day 6 team finish line:** a clean clone of `main` can be installed and run by following the README; all required demo tests pass; the repository and PDF are complete; every member can locate their code and explain the system.

## 6. Physical meetings — minimum recommendation

Two in-person sessions are strongly recommended; daily coding can happen remotely.

1. **Day 3 integration session:** essential early test with all four people, the server laptop and all four phones. Find LAN/firewall/hotspot problems while there is still time to fix them.
2. **Day 5 full rehearsal:** repeat the complete TA demo with the exact equipment and network intended for evaluation. Include a fifth laptop-browser client, airplane-mode tests, simultaneous sends, group recovery and metrics.

Use the same Wi-Fi/hotspot intended for the evaluation. If connected devices cannot reach the laptop or one another, test another router/hotspot; do not assume this is an application-code bug. Bring chargers and set phone screen timeouts to at least 10 minutes.

If two meetups are genuinely impossible, do not skip physical network testing entirely: combine the integration and rehearsal into one long session no later than Day 5, leaving Day 6 for fixes only. This is a fallback, not the preferred plan.

## 7. Escalation rules

- If a dependency handoff is late, the owner must tell the dependent member immediately and provide a working stub/mock response.
- If both protocols are not working by Day 2 end, pause UI polish, benchmarks and optional work; Member 1 and Member 2 pair on the shared service/HTTP integration, while Member 3 supports storage and Member 4 tests the client.
- If direct offline recovery is not working by Day 3, group UI polish is paused until recovery is fixed.
- If group offline recovery is not working by Day 4, Member 1, Member 3 and Member 4 pair on the shared membership/sync path.
- If the dashboard is late, show the two required live metrics first (active clients and accepted messages per second); do not spend time on a third metric before those work.
- Do not silently change an API, schema, cursor rule or message field to get around a blocker. Update the interface contract and notify everyone.
