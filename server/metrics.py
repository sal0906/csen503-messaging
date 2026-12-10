"""Member 2: live aggregate metrics and dashboard API.

Member 1 calls the WebSocket / accepted-message / dispatch hooks. Member 2 (http_chat.py)
calls the HTTP activity and dispatch hooks. Metric definitions: docs/INTERFACE.md section 9.

All state lives in memory and is touched only from the event-loop thread. The hooks
contain no `await`, so no locking is needed. The hooks never raise, so a metrics bug
cannot break chat.
"""

import time
from collections import deque

from fastapi import APIRouter

router = APIRouter()

HTTP_ACTIVE_SECONDS = 10.0        # an HTTP tab counts as active this long after its last poll/send
THROUGHPUT_WINDOW_SECONDS = 10.0  # accepted messages/second is averaged over this trailing window
LATENCY_WINDOW_SECONDS = 60.0     # average dispatch latency uses samples from this trailing window
PENDING_TIMEOUT_SECONDS = 60.0    # drop un-dispatched timing entries after this long

# Monotonic clock; tests replace it to move time forward without sleeping.
_clock = time.monotonic

# browser-tab id -> ids of its open WebSocket connections. A set per tab means an old
# socket closing cannot unregister a newer reconnect from the same tab.
_ws_connections: dict[str, set[str]] = {}
# browser-tab id -> time of its last HTTP poll/send
_http_last_seen: dict[str, float] = {}
# times at which a new unique message was accepted
_accepted_at: deque[float] = deque()
# message_id -> time it was committed, until its first recipient dispatch
_pending_dispatch: dict[int, float] = {}
# (time of dispatch, latency in ms) for first recipient dispatches
_latency_samples: deque[tuple[float, float]] = deque()


def register_websocket(client_id: str, connection_id: str) -> None:
    _ws_connections.setdefault(client_id, set()).add(connection_id)


def unregister_websocket(client_id: str, connection_id: str) -> None:
    connections = _ws_connections.get(client_id)
    if connections is None:
        return
    connections.discard(connection_id)
    if not connections:
        del _ws_connections[client_id]


def touch_http_client(client_id: str) -> None:
    _http_last_seen[client_id] = _clock()


def record_message_accepted(message_id: int) -> None:
    """Called only when a message was newly inserted (a duplicate retry is not counted)."""
    now = _clock()
    _accepted_at.append(now)
    _pending_dispatch[message_id] = now
    _prune(now)


def dispatch_clock() -> float:
    return _clock()


def record_messages_dispatched(
    recipient_user_id: int,
    messages: list,
    receiver_ready_at: float,
) -> None:
    now = _clock()
    _prune(now)

    for message in messages:
        if message.sender_id == recipient_user_id:
            continue

        committed_at = _pending_dispatch.get(message.message_id)
        if committed_at is None or receiver_ready_at >= committed_at:
            continue

        del _pending_dispatch[message.message_id]
        _latency_samples.append((now, (now - committed_at) * 1000))

def _prune(now: float) -> None:
    """Drop entries that no longer affect any metric, so memory stays bounded."""
    while _accepted_at and now - _accepted_at[0] > THROUGHPUT_WINDOW_SECONDS:
        _accepted_at.popleft()
    while _latency_samples and now - _latency_samples[0][0] > LATENCY_WINDOW_SECONDS:
        _latency_samples.popleft()
    for message_id in [m for m, t in _pending_dispatch.items() if now - t > PENDING_TIMEOUT_SECONDS]:
        del _pending_dispatch[message_id]
    for client_id in [c for c, t in _http_last_seen.items() if now - t > HTTP_ACTIVE_SECONDS]:
        del _http_last_seen[client_id]


def snapshot() -> dict:
    """The JSON returned by GET /api/metrics."""
    now = _clock()
    _prune(now)
    websocket_clients = set(_ws_connections)
    http_clients = set(_http_last_seen)
    average_latency = (
        sum(ms for _, ms in _latency_samples) / len(_latency_samples) if _latency_samples else None
    )
    return {
        # Unique browser tabs across both protocols (a tab mid-switch is counted once).
        "active_clients": len(websocket_clients | http_clients),
        "active_websocket_clients": len(websocket_clients),
        "active_http_clients": len(http_clients - websocket_clients),
        "accepted_messages_per_second": round(len(_accepted_at) / THROUGHPUT_WINDOW_SECONDS, 2),
        "average_dispatch_latency_ms": None if average_latency is None else round(average_latency, 1),
    }


def reset() -> None:
    """Clear all state (used by tests and before a benchmark run)."""
    _ws_connections.clear()
    _http_last_seen.clear()
    _accepted_at.clear()
    _pending_dispatch.clear()
    _latency_samples.clear()


@router.get("/api/metrics")
async def get_metrics():
    return snapshot()
