# Performance measurements

Member 2 owns the measurements and results table. The V1 rubric expects a stated method and setup, 10+ samples, results in a table/chart, and a short explanation. Use the same laptop, phones, hotspot, payload size and device positions for protocol comparisons. Record message size, client count, protocol, network/distance, sample count, and the measurement method.

## Measurement 1 — server-observed dispatch latency (HTTP vs WebSocket)

- Definition: time from the server committing a new message to the server sending the first synchronization batch containing that message to a recipient other than the sender.
- Use `time.monotonic()` on the server for both timestamps; do not subtract phone clocks.
- The sender's own acknowledgement/batch is not the recipient measurement.
- Run 30 messages per protocol with the same 256-byte payload, two active chatting phones and two other connected clients. Alternate protocol order between trials if practical.
- Report average and median in milliseconds. Label this accurately as server-observed dispatch latency, not phone-render time or one-way network latency.

## Measurement 2 — unique-message throughput (HTTP vs WebSocket)

- Definition: unique persisted messages received per second during a fixed send burst.
- Run 10 trials per protocol, each with 100 messages of the same 256-byte payload, using the same two senders and recipients/client count.
- Count unique `message_id` values received, not send attempts or duplicate retries.
- Report messages/second and explain any difference.

## Measurement 3 — offline catch-up time (direct vs group)

- Definition: on the offline recipient's browser, time from network restoration (`online` event) until the last missed message is displayed.
- Use the same protocol for both cases (WebSocket is recommended), same network and same 20-message payload set. Compare one direct conversation with one group conversation containing at least three members total.
- Run at least 10 trials per case. The offline recipient must not refresh or reopen the app.
- Report average and median catch-up time. Explain the effect, if any, of group membership/fan-out.

## Results table template

Copy the template to the report and fill it with measured values; do not invent or estimate results.

| Metric | Scenario | Setup | Samples | Average | Median | Explanation |
|---|---|---|---:|---:|---:|---|
| Dispatch latency | HTTP | 256-byte payload; 4 clients | 30 | — | — | — |
| Dispatch latency | WebSocket | Same setup | 30 | — | — | — |
| Throughput | HTTP | 100 messages/trial; same clients | 10 trials | — | — | — |
| Throughput | WebSocket | Same setup | 10 trials | — | — | — |
| Offline catch-up | Direct | 20 missed messages; WebSocket | 10 | — | — | — |
| Offline catch-up | Group | Same message count/protocol | 10 | — | — | — |

Keep raw measurements in `results.csv` or another clearly named file. Do not report values until they have actually been measured.
