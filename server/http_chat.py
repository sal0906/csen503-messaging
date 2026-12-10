"""Member 2: HTTP send and long-poll receive using Member 1's shared chat service.

Protocol: docs/INTERFACE.md section 4. This module only adapts HTTP to the shared
service: it never touches SQLite and does not validate messages itself.
"""

from fastapi import APIRouter, Header, HTTPException, Query, Request

from . import accounts, chat_service, metrics
from .contracts import ChatError, Message, MessageBatch, SendMessage

router = APIRouter()


@router.post("/api/messages", response_model=Message)
async def send_message(
    payload: SendMessage,
    request: Request,
    client_id: str = Header(alias="X-Client-ID"),
):
    """Persist one message. A retry with the same client_message_id returns the original."""
    user_id = accounts.require_user_id(request)  # 401 if there is no valid session
    metrics.touch_http_client(client_id)
    try:
        return await chat_service.send_message(user_id, payload)
    except ChatError as exc:  # NotAMember -> 403, ConversationNotFound -> 404
        raise HTTPException(exc.status_code, str(exc) or type(exc).__name__)


@router.get("/api/messages", response_model=MessageBatch)
async def poll_messages(
    request: Request,
    after: int = Query(default=0, ge=0),
    timeout: float = Query(default=5, ge=0, le=5),
    client_id: str = Header(alias="X-Client-ID"),
):
    """Long poll: return messages with message_id > after, waiting up to `timeout` seconds."""
    user_id = accounts.require_user_id(request)
    poll_started_at = metrics.dispatch_clock()
    metrics.touch_http_client(client_id)

    # Mandatory order (INTERFACE.md section 7): snapshot the version BEFORE querying, so a
    # message committed between the query and the wait is never missed.
    observed_version = chat_service.get_change_version(user_id)
    batch = await chat_service.sync_messages(user_id, after)
    if not batch.messages and timeout > 0:
        await chat_service.wait_for_change(user_id, observed_version, timeout)
        batch = await chat_service.sync_messages(user_id, after)

    if batch.messages:
        metrics.record_messages_dispatched(
            user_id, batch.messages, poll_started_at
        )

    metrics.touch_http_client(client_id)  # the long poll itself can last up to 5 s
    return batch