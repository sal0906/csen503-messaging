"""Member 2 Day 2: long poll against Member 1's REAL chat_service, with fake storage.

Checks the race-safe sequence and many simultaneous waiters, without needing Member 3's
database or login. Needs Member 1's chat_service merged. Run from the project root:

    python -m pytest tests/test_member2_longpoll.py
(needs:  pip install pytest httpx)
"""

import asyncio
import time
import uuid
from datetime import datetime, timezone

import httpx
import pytest
from fastapi import FastAPI

from server import accounts, chat_service, http_chat, metrics, storage
from server.contracts import Message

MEMBERS = {1: [1, 2, 3]}  # conversation 1 has users 1, 2 and 3; user 4 is not in it


class FakeStore:
    """Tiny in-memory stand-in for Member 3's storage."""

    def __init__(self):
        self.messages: list[Message] = []

    def save_message(self, sender_id, request):
        for message in self.messages:  # idempotent retry
            if message.sender_id == sender_id and message.client_message_id == request.client_message_id:
                return message, False
        message = Message(
            client_message_id=request.client_message_id,
            conversation_id=request.conversation_id,
            text=request.text,
            message_id=len(self.messages) + 1,
            sender_id=sender_id,
            created_at=datetime.now(timezone.utc),
        )
        self.messages.append(message)
        return message, True

    def get_conversation_members(self, conversation_id):
        return MEMBERS[conversation_id]

    def messages_after(self, user_id, after):
        return [m for m in self.messages
                if m.message_id > after and user_id in MEMBERS[m.conversation_id]]


@pytest.fixture
def app(monkeypatch):
    store = FakeStore()
    monkeypatch.setattr(storage, "save_message", store.save_message)
    monkeypatch.setattr(storage, "get_conversation_members", store.get_conversation_members)
    monkeypatch.setattr(storage, "messages_after", store.messages_after)
    monkeypatch.setattr(accounts, "require_user_id", lambda request: int(request.headers["X-Test-User"]))
    chat_service._versions.clear()
    chat_service._waiters.clear()
    metrics.reset()
    application = FastAPI()
    application.include_router(http_chat.router)
    application.include_router(metrics.router)
    yield application
    metrics.reset()


def client_for(app):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test")


def headers(user_id, tab):
    return {"X-Test-User": str(user_id), "X-Client-ID": tab}


def body(text="hello"):
    return {"client_message_id": str(uuid.uuid4()), "conversation_id": 1, "text": text}


def test_message_sent_while_poll_is_waiting_arrives_immediately(app):
    async def scenario():
        async with client_for(app) as client:
            poll = asyncio.create_task(client.get("/api/messages?after=0&timeout=5", headers=headers(2, "tab-b")))
            await asyncio.sleep(0.2)  # let the poll start waiting
            started = time.monotonic()
            await client.post("/api/messages", json=body("hi"), headers=headers(1, "tab-a"))
            response = await poll
            return response.json(), time.monotonic() - started

    data, elapsed = asyncio.run(scenario())
    assert [m["text"] for m in data["messages"]] == ["hi"]
    assert elapsed < 1.0


def test_message_committed_between_query_and_wait_is_not_lost(app, monkeypatch):
    """The race from INTERFACE.md section 7: the commit lands after the snapshot + query."""
    real_sync = chat_service.sync_messages
    state = {"injected": False}

    async def sync_then_inject(user_id, after):
        batch = await real_sync(user_id, after)
        if not state["injected"]:
            state["injected"] = True  # a message commits right after the first (empty) query
            await chat_service.send_message(1, http_chat.SendMessage(**body("raced")))
        return batch

    monkeypatch.setattr(chat_service, "sync_messages", sync_then_inject)

    async def scenario():
        async with client_for(app) as client:
            started = time.monotonic()
            response = await client.get("/api/messages?after=0&timeout=5", headers=headers(2, "tab-b"))
            return response.json(), time.monotonic() - started

    data, elapsed = asyncio.run(scenario())
    assert [m["text"] for m in data["messages"]] == ["raced"]
    assert elapsed < 1.0  # returned at once, not after the 5 s timeout


def test_many_simultaneous_waiters_all_wake_up(app):
    async def scenario():
        async with client_for(app) as client:
            # three tabs of user 2, one tab of user 3, and user 4 who is not in the conversation
            polls = [
                asyncio.create_task(client.get("/api/messages?after=0&timeout=2", headers=headers(2, f"tab-{i}")))
                for i in range(3)
            ]
            polls.append(asyncio.create_task(client.get("/api/messages?after=0&timeout=2", headers=headers(3, "tab-c"))))
            outsider = asyncio.create_task(client.get("/api/messages?after=0&timeout=1", headers=headers(4, "tab-d")))
            await asyncio.sleep(0.2)
            started = time.monotonic()
            await client.post("/api/messages", json=body("to everyone"), headers=headers(1, "tab-a"))
            results = await asyncio.gather(*polls)
            woke_after = time.monotonic() - started
            outsider_response = await outsider
            return results, woke_after, outsider_response.json()

    results, woke_after, outsider_data = asyncio.run(scenario())
    assert all([m["text"] for m in r.json()["messages"]] == ["to everyone"] for r in results)
    assert woke_after < 1.0                    # none of them waited for its 2 s timeout
    assert outsider_data == {"messages": []}   # a non-member never sees the private chat


def test_silent_waiter_does_not_delay_other_users(app):
    async def scenario():
        async with client_for(app) as client:
            silent = asyncio.create_task(client.get("/api/messages?after=0&timeout=3", headers=headers(4, "tab-silent")))
            await asyncio.sleep(0.1)
            started = time.monotonic()
            await client.post("/api/messages", json=body("ping"), headers=headers(1, "tab-a"))
            response = await client.get("/api/messages?after=0&timeout=5", headers=headers(2, "tab-b"))
            fast = time.monotonic() - started
            silent.cancel()
            return response.json(), fast

    data, fast = asyncio.run(scenario())
    assert [m["text"] for m in data["messages"]] == ["ping"]
    assert fast < 1.0


def test_timeout_returns_empty_batch_after_the_wait(app):
    async def scenario():
        async with client_for(app) as client:
            started = time.monotonic()
            response = await client.get("/api/messages?after=0&timeout=0.5", headers=headers(2, "tab-b"))
            return response.json(), time.monotonic() - started

    data, elapsed = asyncio.run(scenario())
    assert data == {"messages": []}
    assert 0.4 < elapsed < 1.5


def test_retry_with_same_client_message_id_is_not_duplicated_or_counted(app):
    async def scenario():
        async with client_for(app) as client:
            payload = body("once")
            first = await client.post("/api/messages", json=payload, headers=headers(1, "tab-a"))
            second = await client.post("/api/messages", json=payload, headers=headers(1, "tab-a"))
            polled = await client.get("/api/messages?after=0&timeout=0", headers=headers(2, "tab-b"))
            snap = await client.get("/api/metrics")
            return first.json(), second.json(), polled.json(), snap.json()

    first, second, polled, snap = asyncio.run(scenario())
    assert first["message_id"] == second["message_id"]
    assert len(polled["messages"]) == 1
    assert snap["accepted_messages_per_second"] == 0.1  # one unique message in the 10 s window
    assert snap["average_dispatch_latency_ms"] is not None
