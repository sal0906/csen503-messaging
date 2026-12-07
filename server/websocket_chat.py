"""Member 1: WebSocket send, ordered sync, per-socket notifications and cleanup.

The browser connects to /ws?client_id=<tab UUID>. Authenticate from the same-origin
session cookie. Use a per-socket send lock for ack/batch/changed frames.
"""

from fastapi import APIRouter, WebSocket

router = APIRouter()


@router.websocket("/ws")
async def chat_socket(socket: WebSocket):
    await socket.accept()
    await socket.close(code=1013, reason="WebSocket messaging is a starter stub")
