"""Member 1: WebSocket send, ordered sync, per-socket notifications and cleanup.

The browser connects to /ws?client_id=<tab UUID>. Authentication uses the same-origin
session cookie. Frame formats are defined in server/contracts.py and docs/INTERFACE.md.

Per connection we run:
  * the receive loop (this coroutine): handles `send` and `sync` frames one at a time,
    so a client never has two overlapping syncs;
  * a notifier task: waits on the shared notification hub and pushes `changed`.

Every outgoing frame goes through one per-socket lock, so ack/batch/changed can never
interleave. Sockets share nothing else, so a slow or dead socket cannot block another.
"""

import asyncio
import json
import logging
import uuid

from fastapi import APIRouter, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel, ValidationError

from . import accounts, chat_service, metrics
from .contracts import (
    WS_CLOSE_UNAUTHORIZED,
    ChatError,
    WsAck,
    WsBatch,
    WsChanged,
    WsError,
    WsSend,
    WsSync,
    ws_client_frame,
)

log = logging.getLogger(__name__)
router = APIRouter()

SEND_TIMEOUT = 10.0    # seconds a single frame may take to reach the phone
NOTIFY_WAIT = 30.0     # re-arm period for the notifier loop (a wake-up is instant)


@router.websocket("/ws")
async def chat_socket(socket: WebSocket, client_id: str = Query(min_length=1, max_length=64)):
    await socket.accept()

    # 1. Authenticate from the session cookie. Accept first so the browser can read the close code.
    user_id = accounts.websocket_user_id(socket)
    if user_id is None:
        await socket.close(code=WS_CLOSE_UNAUTHORIZED, reason="Not authenticated")
        return

    # Older metrics implementations can still record dispatches without a timestamp.
    dispatch_clock = getattr(metrics, "dispatch_clock", None)
    ws_ready_at = dispatch_clock() if dispatch_clock is not None else None
    send_lock = asyncio.Lock()

    async def send_frame(frame: BaseModel) -> None:
        # Serialize with pydantic's JSON encoder; never build JSON by hand.
        async with send_lock:
            await asyncio.wait_for(socket.send_text(frame.model_dump_json()), SEND_TIMEOUT)

    connection_id = uuid.uuid4().hex
    chat_service.call_metric(metrics.register_websocket, client_id, connection_id)

    # Two halves of one connection. If EITHER ends (client left, send timed out, bug), the
    # whole connection is torn down: a phone that can no longer be notified must reconnect
    # and re-sync rather than sit "connected" while silently missing every `changed`.
    receiver = asyncio.create_task(
        _receive_loop(socket, user_id, send_frame, ws_ready_at)
    )
    notifier = asyncio.create_task(_notify_loop(user_id, send_frame))
    try:
        done, _ = await asyncio.wait({receiver, notifier}, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            error = task.exception()
            # A normal disconnect (tab closed, airplane mode caught by the ping timeout) is not an error.
            if error is not None and not isinstance(error, WebSocketDisconnect):
                log.info("websocket for user %s ended with an error", user_id, exc_info=error)
    finally:
        # Cleanup that matters comes first and contains no `await`, so even if this handler
        # is itself cancelled (e.g. server shutdown) the connection is still unregistered.
        chat_service.call_metric(metrics.unregister_websocket, client_id, connection_id)
        for task in (receiver, notifier):
            task.cancel()
        await asyncio.gather(receiver, notifier, return_exceptions=True)
        try:
            await socket.close()
        except Exception:
            pass  # already closed


async def _receive_loop(
    socket: WebSocket, user_id: int, send_frame, ws_ready_at: float | None
) -> None:
    """Handle client frames one at a time, so a client never has two overlapping syncs."""
    while True:
        raw = await socket.receive_text()
        await _handle_frame(raw, user_id, send_frame, ws_ready_at)


async def _handle_frame(
    raw: str, user_id: int, send_frame, ws_ready_at: float | None
) -> None:
    """Validate and dispatch one client frame. Bad input gets an error frame, not a disconnect."""
    try:
        frame = ws_client_frame.validate_json(raw)
    except ValidationError as exc:
        await send_frame(WsError(
            code=422,
            detail=_short(exc),
            client_message_id=_rejected_send_id(raw),
        ))
        return

    if isinstance(frame, WsSend):
        try:
            # shield: if this connection is torn down mid-send, the save-and-notify still
            # runs to completion, so a committed message is never left un-notified.
            message = await asyncio.shield(chat_service.send_message(user_id, frame.message))
        except ChatError as exc:
            await send_frame(WsError(
                code=exc.status_code,
                detail=str(exc) or type(exc).__name__,
                client_message_id=frame.message.client_message_id,
            ))
            return
        await send_frame(WsAck(message=message))

    elif isinstance(frame, WsSync):
        batch = await chat_service.sync_messages(user_id, frame.after)
        await send_frame(WsBatch(messages=batch.messages))
        # Report dispatch after the batch has actually been sent to the phone.
        if batch.messages:
            timing_args = () if ws_ready_at is None else (ws_ready_at,)
            chat_service.call_metric(
                metrics.record_messages_dispatched, user_id, batch.messages, *timing_args
            )


async def _notify_loop(user_id: int, send_frame) -> None:
    """Push `changed` whenever a message is committed in one of the user's conversations.

    Reads the version BEFORE waiting, exactly like the HTTP long poll, so a commit that
    lands between two iterations is never missed. Several commits may coalesce into one
    `changed`; that is fine because the client then syncs from its cursor.
    """
    observed = chat_service.get_change_version(user_id)
    while True:
        await chat_service.wait_for_change(user_id, observed, NOTIFY_WAIT)
        current = chat_service.get_change_version(user_id)
        if current != observed:
            observed = current
            await send_frame(WsChanged())


def _rejected_send_id(raw: str) -> uuid.UUID | None:
    """Recover a valid correlation ID from a rejected send frame."""
    try:
        frame = json.loads(raw)
    except (ValueError, RecursionError):
        return None

    if not isinstance(frame, dict) or frame.get("type") != "send":
        return None
    message = frame.get("message")
    if not isinstance(message, dict):
        return None
    client_message_id = message.get("client_message_id")
    if not isinstance(client_message_id, str):
        return None

    try:
        return uuid.UUID(client_message_id)
    except ValueError:
        return None


def _short(exc: ValidationError) -> str:
    """One-line description of the first validation problem."""
    first = exc.errors()[0]
    location = ".".join(str(part) for part in first["loc"])
    return f"{location}: {first['msg']}"
