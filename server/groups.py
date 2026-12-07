"""Member 3: direct/group conversation routes and membership authorization.

This module owns conversation APIs. Member 4 consumes these routes; it does not
implement backend conversation logic. See docs/INTERFACE.md for request/response shapes.
"""

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

router = APIRouter()


class NewDirectChat(BaseModel):
    recipient_id: int = Field(gt=0)


class NewGroup(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    # Other participants only; the server adds the creator. At least two others
    # are required so the group has at least three members total.
    member_ids: list[int] = Field(min_length=2)


@router.get("/api/conversations")
async def conversations():
    raise HTTPException(501, "Conversation listing is a starter stub")


@router.post("/api/conversations/direct")
async def direct_chat(request: NewDirectChat):
    raise HTTPException(501, "Direct chat creation is a starter stub")


@router.post("/api/conversations/group", status_code=201)
async def group_chat(request: NewGroup):
    raise HTTPException(501, "Group creation is a starter stub")
