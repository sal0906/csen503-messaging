# CSEN 503 - Real-Time Client-Server Messaging

A Python/FastAPI server on a laptop serves a browser chat app that phones can use on the same Wi-Fi or hotspot. Users can register, sign in, exchange direct and group messages, and recover missed messages after reconnecting. SQLite preserves accounts and chat history across server restarts.

The chat supports **WebSocket** and **HTTP long polling**. Both use the same message store and conversation history, so you can switch protocols using **Messaging mode**. The [design report](CSEN%20503%20Design%20Report.pdf) describes the protocols, features, and measured performance.

## Run locally

You need Python 3.10 or later and a modern browser. Python includes SQLite.

Open a terminal in the project directory and create a virtual environment:

```text
python -m venv .venv
```

Activate it:

```powershell
# Windows PowerShell
.\.venv\Scripts\Activate.ps1
```

```bash
# macOS or Linux
source .venv/bin/activate
```

Install the dependencies and start Uvicorn:

```text
python -m pip install -r requirements.txt
python -m uvicorn server.main:app --host 0.0.0.0 --port 8000 --ws-ping-interval 5 --ws-ping-timeout 5
```

- **Laptop.** Open [the chat](http://localhost:8000/), [live metrics](http://localhost:8000/metrics.html), or [the health endpoint](http://localhost:8000/health).
- **Phones.** Join the laptop's Wi-Fi or hotspot. Find the laptop's Wi-Fi IPv4 address with `ipconfig` on Windows, then open `http://<laptop-ip>:8000` on each phone. If a phone cannot connect, check that the firewall allows TCP port 8000 and that the network permits devices to reach each other.
- **Persistence.** Startup creates `data/messaging.sqlite3` automatically. Keep that file to preserve accounts and messages between runs. The demo uses plain HTTP on a local network.

## Use the chat

1. Register an account on each phone and sign in.
2. Select another account and click **Open chat** to create a direct conversation. For a group, open **Create group**, enter a name, and select at least two other users.
3. Send a message. Use **Messaging mode** to switch between **WebSocket** and **HTTP long polling**. After reconnecting, the browser requests messages newer than its last synced message ID.

The [metrics dashboard](http://localhost:8000/metrics.html) shows active browser clients, accepted unique messages per second, and average online dispatch latency.

## Project layout

| Path | Responsibility |
| --- | --- |
| `server/main.py`, `server/contracts.py`, `server/chat_service.py`, `server/websocket_chat.py` | Member 1. Startup, protocol models, shared messaging and WebSocket connections |
| `server/http_chat.py`, `server/metrics.py`, `client/metrics.*`, `benchmarks/` | Member 2. HTTP long polling, metrics dashboard, and performance measurements |
| `server/accounts.py`, `server/storage.py`, `server/groups.py` | Member 3. Accounts, sessions, SQLite, conversations, and membership |
| `client/app.js`, `client/index.html`, `client/styles.css`, browser adapters | Member 4. Phone UI, protocol switching, and reconnect behavior |

- [API and protocol contract](docs/INTERFACE.md)
- [Design decisions](docs/TEAM_DECISIONS.md)
- [Demo and evaluation checklist](docs/DEMO.md)
- [Benchmark methods and results](benchmarks/README.md)

## Tests

From the project directory with the virtual environment active:

```text
python -m pip install pytest httpx
python -m pytest -q
```
