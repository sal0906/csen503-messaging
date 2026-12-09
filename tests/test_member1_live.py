"""Member 1, Day 3: concurrency and failure tests over REAL sockets.

These start the actual Uvicorn server (same ping settings as the demo) in a background
thread and talk to it with a real WebSocket client, so a dropped connection is a genuine
TCP drop, like a phone going into airplane mode. Storage/auth/metrics are still fakes.

Run:  python -m pytest tests/test_member1_live.py -q
"""

import asyncio
import json
import socket
import threading
import time
import uuid

import pytest
import uvicorn
import websockets

from server.main import app
from test_member1 import U1, U2, U3, U4, install_fakes, payload


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture
def live(monkeypatch):
    db, calls = install_fakes(monkeypatch)
    port = _free_port()
    server = uvicorn.Server(uvicorn.Config(
        app, host="127.0.0.1", port=port, log_level="warning",
        ws_ping_interval=5, ws_ping_timeout=5,
    ))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.time() + 10
    while not server.started:
        assert time.time() < deadline, "server did not start"
        time.sleep(0.05)
    yield f"ws://127.0.0.1:{port}", db, calls
    server.should_exit = True
    thread.join(10)


async def open_ws(base, user, tab):
    return await websockets.connect(f"{base}/ws?client_id={tab}", additional_headers={"Cookie": f"session={user}"})


async def send_text(ws, text, conversation, cid=None):
    cid = cid or str(uuid.uuid4())
    await ws.send(json.dumps(payload(cid, text, conversation)))
    return cid


async def recv_type(ws, wanted, timeout=2.0):
    """Receive frames until one of type `wanted` arrives (other frame types are skipped)."""
    async def loop():
        while True:
            frame = json.loads(await ws.recv())
            if frame["type"] == wanted:
                return frame
    return await asyncio.wait_for(loop(), timeout)


async def sync_all(ws, after=0):
    await ws.send(json.dumps({"type": "sync", "after": after}))
    return (await recv_type(ws, "batch"))["messages"]


def test_silent_phone_never_delays_others_and_new_device_joins_fast(live):
    base, _, _ = live

    async def scenario():
        silent = await open_ws(base, U1, "silent")           # connected, says nothing, reads nothing
        b = await open_ws(base, U2, "b")
        c = await open_ws(base, U3, "c")

        started = time.monotonic()
        await send_text(b, "hello C", conversation=30)       # B -> C while A is silent
        await recv_type(b, "ack")
        await recv_type(c, "changed")
        assert [m["text"] for m in await sync_all(c)] == ["hello C"]
        assert time.monotonic() - started < 1.0

        # A new device joins while B and C keep chatting.
        join_started = time.monotonic()
        late = await open_ws(base, U4, "late")
        assert time.monotonic() - join_started < 1.0
        await send_text(c, "reply", conversation=30)
        await recv_type(c, "ack")
        await recv_type(b, "changed")
        assert [m["text"] for m in await sync_all(b)][-1] == "reply"
        for ws in (silent, b, c, late):
            await ws.close()

    asyncio.run(scenario())


def test_two_phones_send_at_the_same_moment(live):
    base, db, _ = live

    async def scenario():
        a = await open_ws(base, U1, "a")
        b = await open_ws(base, U2, "b")
        await asyncio.gather(send_text(a, "from A", 10), send_text(b, "from B", 10))
        ack_a, ack_b = await asyncio.gather(recv_type(a, "ack"), recv_type(b, "ack"))
        assert ack_a["message"]["message_id"] != ack_b["message"]["message_id"]
        await a.close()
        await b.close()

    asyncio.run(scenario())
    assert sorted(m.text for m in db.messages) == ["from A", "from B"]


def test_numbered_messages_no_gaps_no_duplicates_including_offline_recipient(live):
    """The rubric's two scenarios: everyone online, and a recipient offline while others send."""
    base, db, _ = live
    per_sender = 10

    async def sender(ws, label):
        for i in range(1, per_sender + 1):
            await send_text(ws, f"{label}-{i}", 20)
            await recv_type(ws, "ack")

    async def scenario():
        a = await open_ws(base, U1, "a")
        b = await open_ws(base, U2, "b")
        # U3 is "in airplane mode": not connected at all while A and B send concurrently.
        await asyncio.gather(sender(a, "A"), sender(b, "B"))
        c = await open_ws(base, U3, "c")
        got = [m["text"] for m in await sync_all(c)]
        expected = {f"{x}-{i}" for x in "AB" for i in range(1, per_sender + 1)}
        assert len(got) == len(set(got)) == 2 * per_sender    # no duplicates
        assert set(got) == expected                           # no gaps
        for label in "AB":                                    # per-sender order preserved
            seq = [int(t.split("-")[1]) for t in got if t.startswith(label)]
            assert seq == sorted(seq)
        # Reconnect sync from the last cursor returns nothing new (no repeats).
        last = max(m.message_id for m in db.messages)
        assert await sync_all(c, after=last) == []
        for ws in (a, b, c):
            await ws.close()

    asyncio.run(scenario())


def test_abrupt_disconnect_is_cleaned_up_and_others_keep_working(live):
    base, _, calls = live

    async def scenario():
        a = await open_ws(base, U1, "a")
        b = await open_ws(base, U2, "b")
        c = await open_ws(base, U3, "c")
        c.transport.abort()                                   # no close frame: like airplane mode / killed tab

        await send_text(a, "after the drop", 20)
        await recv_type(a, "ack")
        await recv_type(b, "changed")
        assert [m["text"] for m in await sync_all(b)] == ["after the drop"]

        deadline = time.monotonic() + 10                      # rubric: count drops within ~10 s
        while ("c" not in {tab for tab, _ in calls["unregistered"]}) and time.monotonic() < deadline:
            await asyncio.sleep(0.1)
        assert "c" in {tab for tab, _ in calls["unregistered"]}
        await a.close()
        await b.close()

    asyncio.run(scenario())


def test_two_tabs_of_one_user_are_both_notified(live):
    base, _, _ = live

    async def scenario():
        a = await open_ws(base, U1, "a")
        tab1 = await open_ws(base, U2, "b-tab1")
        tab2 = await open_ws(base, U2, "b-tab2")
        await send_text(a, "hi", 10)
        await asyncio.gather(recv_type(tab1, "changed"), recv_type(tab2, "changed"))
        for ws in (a, tab1, tab2):
            await ws.close()

    asyncio.run(scenario())


def test_connection_is_torn_down_if_its_notifier_dies(live, monkeypatch):
    """A socket that can no longer be notified must be closed so the phone reconnects and re-syncs.

    Otherwise it would look connected (and count as active) while silently missing every `changed`.
    """
    base, _, calls = live
    from server import chat_service

    async def broken_wait(user_id, observed, timeout):
        raise RuntimeError("simulated notifier failure")

    monkeypatch.setattr(chat_service, "wait_for_change", broken_wait)

    async def scenario():
        ws = await open_ws(base, U1, "doomed")
        with pytest.raises(websockets.ConnectionClosed):
            await asyncio.wait_for(ws.recv(), 3)
        deadline = time.monotonic() + 3
        while not calls["unregistered"] and time.monotonic() < deadline:
            await asyncio.sleep(0.05)
        assert [tab for tab, _ in calls["unregistered"]] == ["doomed"]

    asyncio.run(scenario())
