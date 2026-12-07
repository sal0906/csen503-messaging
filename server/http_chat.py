"""Member 2: HTTP send and long-poll receive using Member 1's shared chat service."""

from fastapi import APIRouter, Header, HTTPException, Query

from .contracts import SendMessage

router = APIRouter()


@router.post("/api/messages")
async def send_message(request: SendMessage, client_id: str = Header(alias="X-Client-ID")):
    raise HTTPException(501, "HTTP send is a starter stub")


@router.get("/api/messages")
async def poll_messages(
    after: int = Query(default=0, ge=0),
    timeout: float = Query(default=5, ge=0, le=5),
    client_id: str = Header(alias="X-Client-ID"),
):
    raise HTTPException(501, "HTTP long polling is a starter stub")
