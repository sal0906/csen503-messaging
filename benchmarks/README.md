# Performance benchmarks

These measurements use project commit `12aebef`. The server and four logical clients ran on the same Windows machine over loopback (`127.0.0.1`, 0 m), with Uvicorn and SQLite in WAL mode. Each message carried 256 ASCII text bytes plus protocol overhead. Online trials used scripted clients. Catch-up trials used headless Chrome with a simulated connection interruption.

[Summary CSV](results.csv) · [Individual samples](samples.csv) · [Design report](../CSEN%20503%20Design%20Report.pdf)

## Methods

- **Online dispatch latency.** Sent 30 messages per protocol after three warm-ups. One sender and one designated recipient were active, with two other clients present. A high-resolution server clock measured from the callback after SQLite saved the message to the first dispatch to that recipient. The recipient's authenticated WebSocket connection or HTTP poll was already open when the message was saved.
- **Unique-message throughput.** Ran 10 bursts per protocol after one warm-up. Two senders sent 50 messages each to the same recipient over two direct chats, with one additional client present. Measured elapsed time from burst start until the recipient received all 100 distinct server message IDs. Reported 100 divided by elapsed seconds.
- **Offline catch-up.** Ran 10 WebSocket catch-up trials each for direct and three-member group chats after one warm-up per case, alternating cases. Interrupted the recipient socket, saved 20 messages through the server's HTTP send endpoint, and reopened the socket route. Timed the simulated browser `online` event until all 20 messages appeared once, in order, with the page kept open.

## Results

| Metric | Scenario | Protocol | Samples or trials | Mean | Median |
| --- | --- | --- | ---: | ---: | ---: |
| Online dispatch latency | Direct | HTTP long polling | 30 | 5.36 ms | 5.28 ms |
| Online dispatch latency | Direct | WebSocket | 30 | 5.17 ms | 5.17 ms |
| Unique-message throughput | Two direct chats | HTTP long polling | 10 | 63.5 msg/s | 63.3 msg/s |
| Unique-message throughput | Two direct chats | WebSocket | 10 | 102.5 msg/s | 103.1 msg/s |
| Offline catch-up | Direct | WebSocket | 10 | 147.8 ms | 149.0 ms |
| Offline catch-up | Group | WebSocket | 10 | 203.8 ms | 142.0 ms |

## Interpretation

- Online dispatch medians were 5.28 ms for HTTP and 5.17 ms for WebSocket, a difference of 0.11 ms in this setup.
- WebSocket sustained a higher mean burst rate in this run. It reuses an open connection, and both protocols share the SQLite write path.
- The group and direct catch-up medians were close. One group trial took 829 ms and raised its mean. The catch-up measurement includes browser retry timing, history retrieval, and rendering.
- These are controlled loopback results. Phone Wi-Fi performance depends on the evaluation network and devices.
