"""Member 1 tests: shared service + WebSocket adapter, using a fake in-memory storage.

Run from the project root:  python -m pytest tests -q
No other member's code is needed: storage, auth and metrics are replaced by fakes.
"""

import asyncio
import concurrent.futures
import threading
from contextlib import contextmanager
from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from server import accounts, chat_service, metrics, storage
from server.contracts import Message, NotAMember
from server.main import app

U1, U2, U3, U4 = 1, 2, 3, 4
MEMBERS = {10: [U1, U2], 20: [U1, U2, U3], 30: [U2, U3]}  # 10, 30 = direct chats, 20 = group; U4 is in none


class FakeDb:
    def __init__(self):
        self.lock = threading.Lock()
        self.messages: list[Message] = []

    def save_message(self, sender_id, request):
        if sender_id not in MEMBERS.get(request.conversation_id, []):
            raise NotAMember("not a member")
        with self.lock:
            for m in self.messages:
                if m.sender_id == sender_id and m.client_message_id == request.client_message_id:
                    return m, False
            m = Message(
                **request.model_dump(),
                message_id=len(self.messages) + 1,
                sender_id=sender_id,
                created_at=datetime.now(timezone.utc),
            )
            self.messages.append(m)
            return m, True

    def messages_after(self, user_id, after):
        return [m for m in self.messages
                if m.message_id > after and user_id in MEMBERS[m.conversation_id]]


def install_fakes(monkeypatch):
    """Replace storage, auth and metrics with fakes. Returns (fake db, recorded metric calls)."""
    db = FakeDb()
    calls = {
        "accepted": [], "dispatched": [], "dispatch_timing_args": [],
        "registered": [], "unregistered": [],
    }

    def record_dispatch(user_id, messages, *timing_args):
        calls["dispatched"].append((user_id, [message.message_id for message in messages]))
        calls["dispatch_timing_args"].append(timing_args)

    monkeypatch.setattr(storage, "initialize_db", lambda: None)
    monkeypatch.setattr(storage, "save_message", db.save_message)
    monkeypatch.setattr(storage, "messages_after", db.messages_after)
    monkeypatch.setattr(storage, "get_conversation_members", lambda cid: MEMBERS[cid])
    monkeypatch.setattr(accounts, "websocket_user_id",
                        lambda ws: int(ws.cookies["session"]) if "session" in ws.cookies else None)
    monkeypatch.setattr(metrics, "record_message_accepted", lambda mid: calls["accepted"].append(mid))
    monkeypatch.setattr(metrics, "record_messages_dispatched", record_dispatch)
    monkeypatch.setattr(metrics, "register_websocket", lambda c, k: calls["registered"].append((c, k)))
    monkeypatch.setattr(metrics, "unregister_websocket", lambda c, k: calls["unregistered"].append((c, k)))
    chat_service._versions.clear()
    chat_service._waiters.clear()
    return db, calls


@pytest.fixture
def env(monkeypatch):
    db, calls = install_fakes(monkeypatch)
    with TestClient(app) as client:
        yield client, db, calls


@contextmanager
def connect(client, user_id, client_id="tab-1"):
    try:
        with client.websocket_connect(f"/ws?client_id={client_id}", headers={"cookie": f"session={user_id}"}) as ws:
            yield ws
    except concurrent.futures.CancelledError:
        # Starlette's TestClient cancels the app task right after sending the disconnect, without
        # waiting for it to finish. A real server does not do that, so this is a harness artifact.
        pass


def next_of(ws, wanted):
    """Receive frames until one of type `wanted` arrives. `ack` and `changed` may come in either order."""
    while True:
        frame = ws.receive_json()
        if frame["type"] == wanted:
            return frame


def payload(cid, text, conversation=10):
    return {"type": "send", "message": {"client_message_id": cid, "conversation_id": conversation, "text": text}}


CID1 = "acbd720a-ec64-4fb5-a778-9c7fe919b53e"
CID2 = "11111111-2222-4333-8444-555555555555"


def test_unauthenticated_socket_is_rejected(env):
    client, _, _ = env
    with client.websocket_connect("/ws?client_id=x") as ws:
        with pytest.raises(WebSocketDisconnect) as info:
            ws.receive_json()
        assert info.value.code == 4401


@pytest.mark.parametrize("has_dispatch_clock", [False, True])
def test_send_ack_changed_and_sync(env, monkeypatch, has_dispatch_clock):
    client, _, calls = env
    ready_at = 25.0
    if has_dispatch_clock:
        monkeypatch.setattr(metrics, "dispatch_clock", lambda: ready_at, raising=False)
    else:
        monkeypatch.delattr(metrics, "dispatch_clock", raising=False)
    with connect(client, U1, "a") as a, connect(client, U2, "b") as b:
        a.send_json(payload(CID1, "Hello"))
        # The sender gets an ack AND a `changed` (it is a member too); their order is not guaranteed.
        frames = {f["type"]: f for f in (a.receive_json(), a.receive_json())}
        assert set(frames) == {"ack", "changed"}
        ack = frames["ack"]
        assert ack["message"]["message_id"] == 1 and ack["message"]["sender_id"] == U1
        assert b.receive_json() == {"type": "changed"}
        ready_at = 50.0  # The recorded timestamp should still be from connection setup.
        b.send_json({"type": "sync", "after": 0})
        batch = b.receive_json()
        assert batch["type"] == "batch" and [m["text"] for m in batch["messages"]] == ["Hello"]
    assert calls["accepted"] == [1]
    assert calls["dispatched"] == [(U2, [1])]
    assert calls["dispatch_timing_args"] == [(25.0,) if has_dispatch_clock else ()]


def test_special_characters_survive_unchanged(env):
    client, _, _ = env
    text = 'مرحبا "q" {x} | \\ \\n \\t\nline2\ttab'
    with connect(client, U1) as a:
        a.send_json(payload(CID1, text))
        assert next_of(a, "ack")["message"]["text"] == text


def test_retry_with_same_client_message_id_is_not_duplicated(env):
    client, db, calls = env
    with connect(client, U1) as a:
        a.send_json(payload(CID1, "once"))
        first = next_of(a, "ack")
        a.send_json(payload(CID1, "once"))
        second = next_of(a, "ack")
        assert second["message"]["message_id"] == first["message"]["message_id"]
    assert len(db.messages) == 1
    assert calls["accepted"] == [1]  # the retry is not counted


def test_non_member_gets_403_and_connection_stays_open(env):
    client, db, _ = env
    with connect(client, U4) as d:
        d.send_json(payload(CID1, "sneaky", conversation=10))
        err = d.receive_json()
        assert err["type"] == "error" and err["code"] == 403 and err["client_message_id"] == CID1
        d.send_json({"type": "sync", "after": 0})  # still alive
        assert d.receive_json() == {"type": "batch", "messages": []}
    assert db.messages == []


def test_malformed_frames_get_error_not_disconnect(env):
    client, db, _ = env
    with connect(client, U1) as a:
        a.send_text("not json")
        assert a.receive_json()["code"] == 422
        a.send_json(payload("nope", "x"))
        error = a.receive_json()
        assert error["code"] == 422 and error["client_message_id"] is None
        a.send_json(payload(CID1, ""))
        error = a.receive_json()
        assert error["code"] == 422 and error["client_message_id"] == CID1
        a.send_json({"type": "teleport"})
        assert a.receive_json()["code"] == 422
        a.send_json({"type": "sync", "after": 0})
        assert a.receive_json()["type"] == "batch"
    assert db.messages == []


def test_group_message_reaches_all_members_but_not_outsiders(env):
    client, _, _ = env
    with connect(client, U1, "a") as a, connect(client, U3, "c") as c, connect(client, U4, "d") as d:
        a.send_json(payload(CID1, "team", conversation=20))
        next_of(a, "ack")
        assert c.receive_json() == {"type": "changed"}
        c.send_json({"type": "sync", "after": 0})
        assert len(c.receive_json()["messages"]) == 1
        d.send_json({"type": "sync", "after": 0})
        assert d.receive_json()["messages"] == []


def test_offline_client_catches_up_on_reconnect(env):
    client, _, _ = env
    with connect(client, U1, "a") as a:
        for i, cid in enumerate([CID1, CID2], 1):
            a.send_json(payload(cid, f"m{i}"))
            next_of(a, "ack")
    with connect(client, U2, "b") as b:  # U2 was never connected; connects later
        b.send_json({"type": "sync", "after": 0})
        assert [m["text"] for m in b.receive_json()["messages"]] == ["m1", "m2"]


def test_disconnect_unregisters_and_others_keep_working(env):
    client, _, calls = env
    with connect(client, U1, "a") as a:
        with connect(client, U2, "b"):
            pass  # b closes abruptly
        a.send_json(payload(CID1, "still works"))
        next_of(a, "ack")
    assert len(calls["registered"]) == 2
    assert {c for c, _ in calls["unregistered"]} == {"a", "b"}


# --- notification hub (no sockets) -------------------------------------------------------

def test_wait_for_change_wakes_every_waiter():
    async def scenario():
        chat_service._versions.clear()
        chat_service._waiters.clear()
        observed = chat_service.get_change_version(U1)
        waiters = [asyncio.create_task(chat_service.wait_for_change(U1, observed, 5)) for _ in range(5)]
        await asyncio.sleep(0.05)
        chat_service._notify([U1])
        await asyncio.wait_for(asyncio.gather(*waiters), 1)  # all five, not just one
        assert chat_service._waiters == {}
    asyncio.run(scenario())


def test_change_between_snapshot_and_wait_is_not_missed():
    async def scenario():
        chat_service._versions.clear()
        chat_service._waiters.clear()
        observed = chat_service.get_change_version(U1)
        chat_service._notify([U1])  # commit lands after the snapshot, before the wait
        await asyncio.wait_for(chat_service.wait_for_change(U1, observed, 5), 0.5)
    asyncio.run(scenario())


def test_wait_times_out_and_cleans_up():
    async def scenario():
        chat_service._versions.clear()
        chat_service._waiters.clear()
        await chat_service.wait_for_change(U1, chat_service.get_change_version(U1), 0.1)
        assert chat_service._waiters == {}
    asyncio.run(scenario())
