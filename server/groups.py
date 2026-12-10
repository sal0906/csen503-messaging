"""Member 3: direct/group conversation routes and membership authorization.

This module owns conversation APIs. Member 4 consumes these routes; it does not
implement backend conversation logic. See docs/INTERFACE.md for request/response shapes.
"""

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from . import accounts, storage

router = APIRouter()


class NewDirectChat(BaseModel):
    recipient_id: int = Field(gt=0)


class NewGroup(BaseModel):
    name: str = Field(min_length=1, max_length=50)
    # Other participants only; the server adds the creator. At least two others
    # are required so the group has at least three members total.
    member_ids: list[int] = Field(min_length=2)


@router.get("/api/conversations")
async def conversations(request: Request):
    # Identify the authenticated user.
    user_id = accounts.require_user_id(request)

    # Retrieve their conversations.
    conversation_list = storage.list_conversations(user_id)

    return {"conversations": conversation_list}


@router.post("/api/conversations/direct")
async def direct_chat(payload: NewDirectChat, request: Request):
    # Identify the authenticated user.
    user_id = accounts.require_user_id(request)

    # Prevent users from creating direct conversations with themselves.
    if payload.recipient_id == user_id:
        raise HTTPException(
            status_code=400,
            detail="Cannot create a direct conversation with yourself"
        )


    # Create the conversation or retrieve the existing one.
    try:
        conversation = storage.get_or_create_direct_conversation(
            user_id,
            payload.recipient_id
        )

    except ValueError:
        raise HTTPException(
            status_code=404,
            detail="Recipient not found"
        )

    return {"conversation": conversation}


@router.post("/api/conversations/group", status_code=201)
async def group_chat(payload: NewGroup, request: Request):
    # Identify the authenticated creator.
    user_id = accounts.require_user_id(request)

    # Create the group and its memberships.
    try:
        conversation = storage.create_group_conversation(
            user_id,
            payload.name,
            payload.member_ids
        )

    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail=str(exc)
        )

    except LookupError as exc:
        raise HTTPException(
            status_code=404,
            detail=str(exc)
        )

    return {"conversation": conversation}
