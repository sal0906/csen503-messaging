"""Member 2: live aggregate metrics and dashboard API.

Member 1 calls the WebSocket/accepted-message/dispatch hooks. Member 2 calls the
HTTP activity/dispatch hooks. See docs/INTERFACE.md for exact metric definitions.
"""

from fastapi import APIRouter, HTTPException

router = APIRouter()


def register_websocket(client_id: str, connection_id: str) -> None:
    raise NotImplementedError("Member 2: register an active WebSocket client")


def unregister_websocket(client_id: str, connection_id: str) -> None:
    raise NotImplementedError("Member 2: remove a disconnected WebSocket client")


def touch_http_client(client_id: str) -> None:
    raise NotImplementedError("Member 2: update HTTP client last-seen time")


def record_message_accepted(message_id: int) -> None:
    raise NotImplementedError("Member 2: record a newly inserted unique message")


def record_messages_dispatched(recipient_user_id: int, messages: list) -> None:
    raise NotImplementedError("Member 2: record first recipient batch dispatches")


@router.get("/api/metrics")
async def metrics():
    raise HTTPException(501, "Metrics are a starter stub")
