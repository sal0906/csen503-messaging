"""Member 2 tests: HTTP routes and metrics, with Member 1/3 dependencies replaced by fakes.

Run from the project root:  python -m pytest tests/test_member2.py
(needs:  pip install pytest httpx)
"""

import uuid
from datetime import datetime, timezone

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from server import accounts, chat_service, http_chat, metrics
from server.contracts import Message, MessageBatch, NotAMember


def make_message(message_id, sender_id=1, conversation_id=1):
    return Message(
        client_message_id=uuid.uuid4(),
        conversation_id=conversation_id,
        text="hi",
        message_id=message_id,
        sender_id=sender_id,
        created_at=datetime.now(timezone.utc),
    )


@pytest.fixture
def clock(monkeypatch):
    """Fake monotonic clock for metrics. clock.now can be advanced by tests."""
    class Clock:
        now = 1000.0

        def __call__(self):
            return self.now

    fake = Clock()
    monkeypatch.setattr(metrics, "_clock", fake)
    metrics.reset()
    yield fake
    metrics.reset()


@pytest.fixture
def client(monkeypatch, clock):
    """App with only the HTTP router; the logged-in user is user 2."""
    monkeypatch.setattr(accounts, "require_user_id", lambda request: 2)
    app = FastAPI()
    app.include_router(http_chat.router)
    app.include_router(metrics.router)
    return TestClient(app)


HEADERS = {"X-Client-ID": "tab-1"}


def payload():
    return {"client_message_id": str(uuid.uuid4()), "conversation_id": 1, "text": "مرحبا\nHello \\n"}


# ----------------------------- HTTP routes ----------------------------- #

def test_send_returns_persisted_message(client, monkeypatch):
    async def fake_send(sender_id, request):
        assert sender_id == 2  # sender comes from the session, never from the client
        return make_message(10, sender_id=sender_id)

    monkeypatch.setattr(chat_service, "send_message", fake_send)
    response = client.post("/api/messages", json=payload(), headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["message_id"] == 10
    assert client.get("/api/metrics").json()["active_http_clients"] == 1


def test_send_preserves_text_exactly(client, monkeypatch):
    seen = {}

    async def fake_send(sender_id, request):
        seen["text"] = request.text
        return make_message(1)

    monkeypatch.setattr(chat_service, "send_message", fake_send)
    body = payload()
    client.post("/api/messages", json=body, headers=HEADERS)
    assert seen["text"] == body["text"]


def test_send_maps_not_a_member_to_403(client, monkeypatch):
    async def fake_send(sender_id, request):
        raise NotAMember("not a member")

    monkeypatch.setattr(chat_service, "send_message", fake_send)
    response = client.post("/api/messages", json=payload(), headers=HEADERS)
    assert response.status_code == 403


def test_send_rejects_empty_text_and_missing_client_id(client):
    bad = payload() | {"text": ""}
    assert client.post("/api/messages", json=bad, headers=HEADERS).status_code == 422
    assert client.post("/api/messages", json=payload()).status_code == 422


def test_unauthenticated_requests_get_401(monkeypatch, clock):
    def deny(request):
        raise HTTPException(401, "not logged in")

    monkeypatch.setattr(accounts, "require_user_id", deny)
    app = FastAPI()
    app.include_router(http_chat.router)
    c = TestClient(app)
    assert c.get("/api/messages", headers=HEADERS).status_code == 401
    assert c.post("/api/messages", json=payload(), headers=HEADERS).status_code == 401


def test_poll_returns_immediately_when_messages_exist(client, monkeypatch):
    async def fake_sync(user_id, after):
        return MessageBatch(messages=[make_message(5)])

    async def must_not_wait(*args):
        raise AssertionError("should not wait when messages already exist")

    monkeypatch.setattr(chat_service, "get_change_version", lambda user_id: 0)
    monkeypatch.setattr(chat_service, "sync_messages", fake_sync)
    monkeypatch.setattr(chat_service, "wait_for_change", must_not_wait)
    response = client.get("/api/messages?after=0&timeout=5", headers=HEADERS)
    assert [m["message_id"] for m in response.json()["messages"]] == [5]


def test_poll_snapshots_version_before_query_then_waits_then_requeries(client, monkeypatch):
    calls = []
    results = iter([MessageBatch(messages=[]), MessageBatch(messages=[make_message(7)])])

    def fake_version(user_id):
        calls.append("version")
        return 3

    async def fake_sync(user_id, after):
        calls.append(f"sync(after={after})")
        return next(results)

    async def fake_wait(user_id, observed_version, timeout):
        calls.append(f"wait(v={observed_version},t={timeout})")

    monkeypatch.setattr(chat_service, "get_change_version", fake_version)
    monkeypatch.setattr(chat_service, "sync_messages", fake_sync)
    monkeypatch.setattr(chat_service, "wait_for_change", fake_wait)
    response = client.get("/api/messages?after=4&timeout=5", headers=HEADERS)
    assert calls == ["version", "sync(after=4)", "wait(v=3,t=5.0)", "sync(after=4)"]
    assert [m["message_id"] for m in response.json()["messages"]] == [7]


def test_poll_timeout_returns_empty_batch(client, monkeypatch):
    async def fake_sync(user_id, after):
        return MessageBatch(messages=[])

    async def fake_wait(*args):
        return None

    monkeypatch.setattr(chat_service, "get_change_version", lambda user_id: 0)
    monkeypatch.setattr(chat_service, "sync_messages", fake_sync)
    monkeypatch.setattr(chat_service, "wait_for_change", fake_wait)
    assert client.get("/api/messages?after=0&timeout=5", headers=HEADERS).json() == {"messages": []}


def test_poll_validates_query_parameters(client):
    assert client.get("/api/messages?after=-1", headers=HEADERS).status_code == 422
    assert client.get("/api/messages?timeout=30", headers=HEADERS).status_code == 422


# ------------------------------- metrics ------------------------------- #

def test_active_clients_are_unique_tabs_across_protocols(clock):
    metrics.register_websocket("tab-a", "c1")
    metrics.touch_http_client("tab-b")
    metrics.touch_http_client("tab-a")  # same tab seen on both protocols while switching
    snap = metrics.snapshot()
    assert snap["active_clients"] == 2
    assert snap["active_websocket_clients"] == 1
    assert snap["active_http_clients"] == 1


def test_http_client_expires_after_ten_seconds(clock):
    metrics.touch_http_client("tab-b")
    clock.now += 9
    assert metrics.snapshot()["active_http_clients"] == 1
    clock.now += 2
    assert metrics.snapshot()["active_http_clients"] == 0


def test_old_socket_closing_does_not_unregister_a_newer_reconnect(clock):
    metrics.register_websocket("tab-a", "old")
    metrics.register_websocket("tab-a", "new")
    metrics.unregister_websocket("tab-a", "old")
    assert metrics.snapshot()["active_websocket_clients"] == 1
    metrics.unregister_websocket("tab-a", "new")
    assert metrics.snapshot()["active_websocket_clients"] == 0


def test_throughput_is_trailing_ten_second_average(clock):
    for message_id in range(1, 21):
        metrics.record_message_accepted(message_id)
    assert metrics.snapshot()["accepted_messages_per_second"] == 2.0
    clock.now += 11
    assert metrics.snapshot()["accepted_messages_per_second"] == 0.0


def test_latency_counts_first_recipient_dispatch_only(clock):
    metrics.record_message_accepted(1)
    clock.now += 0.05

    # Sender is ignored, even though the receiver was already waiting.
    metrics.record_messages_dispatched(
        1, [make_message(1, sender_id=1)], 999.0
    )
    assert metrics.snapshot()["average_dispatch_latency_ms"] is None

    # First recipient was already waiting when the message was saved.
    metrics.record_messages_dispatched(
        2, [make_message(1, sender_id=1)], 999.0
    )
    assert metrics.snapshot()["average_dispatch_latency_ms"] == pytest.approx(50.0, abs=0.5)

    clock.now += 1

    # Another recipient cannot count the same message's latency again.
    metrics.record_messages_dispatched(
        3, [make_message(1, sender_id=1)], 999.0
    )
    assert metrics.snapshot()["average_dispatch_latency_ms"] == pytest.approx(50.0, abs=0.5)

def test_undispatched_entries_are_pruned_after_sixty_seconds(clock):
    metrics.record_message_accepted(1)
    clock.now += 61
    metrics.snapshot()
    metrics.record_messages_dispatched(
    2, [make_message(1, sender_id=1)], 1000.0
)
    assert metrics.snapshot()["average_dispatch_latency_ms"] is None

def test_latency_excludes_poll_starting_after_message_saved(clock):
    metrics.record_message_accepted(1)
    clock.now += 0.05

    metrics.record_messages_dispatched(
        2, [make_message(1, sender_id=1)], 1000.01
    )

    assert metrics.snapshot()["average_dispatch_latency_ms"] is None

def test_latency_excludes_equal_timestamps(clock):
    metrics.record_message_accepted(1)
    clock.now += 0.05

    metrics.record_messages_dispatched(
        2, [make_message(1, sender_id=1)], 1000.0
    )

    assert metrics.snapshot()["average_dispatch_latency_ms"] is None