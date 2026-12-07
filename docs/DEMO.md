# Evaluation rehearsal checklist — CSEN 503 V1

The TA does not debug the project. Rehearse with the exact laptop, four phones, browser, Wi-Fi/hotspot and server configuration intended for evaluation. Keep phone screen timeouts at 10 minutes or longer. Check for hotspot client isolation.

## Before the TA arrives

- [ ] Start the server on the laptop with host `0.0.0.0`.
- [ ] Confirm all four phones can open the laptop LAN URL without editing phone code/configuration.
- [ ] Open `/metrics.html`; all four phone clients appear in active count.
- [ ] Confirm the laptop firewall allows inbound port 8000.
- [ ] Confirm phones do not lock during the demo.
- [ ] Have one test account per team member and know the login credentials.
- [ ] Have both protocol modes ready in the same UI; no server restart should be needed to switch.

## Core technical tests

- [ ] All four team phones connect; close one app/tab and reconnect it. Metrics reflect the change.
- [ ] Keep phone A connected but silent. Send B-to-C messages; A must not delay them.
- [ ] While B and C chat, join a laptop browser as another client. Existing chat continues.
- [ ] Send from two phones at the same moment. Both messages arrive complete.
- [ ] Send around the four-phone circle; each intended recipient sees the message and unrelated phones do not.
- [ ] Conduct a back-and-forth conversation without reloading.
- [ ] Switch between two direct chats; each chat retains only its own messages.
- [ ] Send Arabic, quotes, braces, pipes, backslashes, literal `\\n` and `\\t`, actual newlines and several rapid messages. Every message remains separate and unchanged.
- [ ] Put B in airplane mode while A remains online. Send numbered messages 1, 2, 3… to B. Restore B's network without touching the app. All missed messages appear automatically, exactly once. Repeat for both protocols.
- [ ] Abruptly close one client or enable airplane mode while others chat. Server does not crash/freeze; other clients continue. Active count drops promptly (target within about 10 seconds).
- [ ] Verify at least two metrics update live without reloading the dashboard.

## Additional feature: registration and persistent storage (3 points)

- [ ] Register a new user and log in.
- [ ] Try a wrong password; it is rejected. Confirm the database stores password hashes, not plaintext passwords.
- [ ] Log in as the same user on a second device; full history appears.
- [ ] Send messages, stop the server process, restart it, log in again; no accepted message is lost.

## Additional feature: group chat (3 points)

- [ ] Create a group with at least three members total and send a message; every member receives it.
- [ ] Put one member in airplane mode, send several group messages, restore the network without touching the app; all missed messages appear exactly once.
- [ ] Inspect one-to-one chats; group messages never appear there.
- [ ] Verify a nonmember cannot send to or retrieve the group's messages.

## Protocol checks

- [ ] HTTP long polling independently supports login, send, receive, direct/group logs, and reconnect catch-up.
- [ ] WebSocket independently supports login, send, receive, direct/group logs, and reconnect catch-up.
- [ ] Explain that HTTP long polling and WebSocket are different application-layer message-exchange protocols; HTTP used only to load the page would not count.
- [ ] Explain the message types, formats, fields and rules for each protocol, plus their differences.

## Performance and documents

- [ ] Three measurements have a stated method, setup, payload size, client count, protocol/network conditions, 10+ samples, results table/chart and short explanation.
- [ ] Include an additional-feature comparison (direct vs group offline catch-up).
- [ ] README and PDF exist in the GitHub repository.
- [ ] PDF is at most 3 pages, single-spaced, 11–12 pt, with headings and bullet points.
- [ ] PDF explains both protocols, both additional features, design decisions/limits and performance results.
- [ ] Repository folders reflect server/client/protocol responsibilities; README explains what the project is and how to run it.
- [ ] Every member has meaningful commits from their own account and can locate/explain their code quickly.

## Oral defense preparation

Every member should be able to explain, without relying on another member:

- The complete path from sending a message to another phone displaying it.
- How HTTP long polling differs from WebSocket.
- How the global per-user cursor and reconnect catch-up work.
- How loss and duplicates are prevented.
- How authentication and password hashing work.
- How direct and group membership authorization works.
- How metrics are counted and how the three performance tests were measured.

The interface is graded for usability and distinct chat logs; visual styling itself is not graded. Do not spend final-day time on decorative UI work at the expense of reliability.
