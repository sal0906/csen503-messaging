"""Member 1: frozen message model, WebSocket frame types and shared error types.

This file is the single source of truth for the data shapes in docs/INTERFACE.md.
Member 1 is its only editor; other members request changes instead of editing it.
"""

from datetime import datetime
from typing import Annotated, Literal, Optional, Union
from uuid import UUID

from pydantic import BaseModel, Field, TypeAdapter


# --------------------------------------------------------------------------- #
# Message model (shared by HTTP and WebSocket)
# --------------------------------------------------------------------------- #

class SendMessage(BaseModel):
    """Payload a client sends. sender_id is never accepted from the client."""

    client_message_id: UUID
    conversation_id: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=4000)


class Message(SendMessage):
    """A persisted message as returned by the server."""

    message_id: int
    sender_id: int
    created_at: datetime


class MessageBatch(BaseModel):
    messages: list[Message]


# --------------------------------------------------------------------------- #
# WebSocket frames: client -> server
# --------------------------------------------------------------------------- #

class WsSend(BaseModel):
    type: Literal["send"]
    message: SendMessage


class WsSync(BaseModel):
    type: Literal["sync"]
    after: int = Field(ge=0)


# Discriminated on "type" so a bad frame gives one clear validation error.
WsClientFrame = Annotated[Union[WsSend, WsSync], Field(discriminator="type")]
ws_client_frame = TypeAdapter(WsClientFrame)


# --------------------------------------------------------------------------- #
# WebSocket frames: server -> client
# --------------------------------------------------------------------------- #

class WsAck(BaseModel):
    type: Literal["ack"] = "ack"
    message: Message


class WsBatch(BaseModel):
    type: Literal["batch"] = "batch"
    messages: list[Message]


class WsChanged(BaseModel):
    type: Literal["changed"] = "changed"


class WsError(BaseModel):
    """Sent instead of an ack when a frame is rejected. `code` mirrors HTTP status codes."""

    type: Literal["error"] = "error"
    code: int
    detail: str
    client_message_id: Optional[UUID] = None


# Application-defined WebSocket close code for "no valid session cookie".
WS_CLOSE_UNAUTHORIZED = 4401


# --------------------------------------------------------------------------- #
# Errors raised by storage (Member 3) and mapped to codes by the adapters
# --------------------------------------------------------------------------- #

class ChatError(Exception):
    """Base class. `status_code` is the HTTP status (and WsError.code) to report."""

    status_code = 400


class ConversationNotFound(ChatError):
    status_code = 404


class NotAMember(ChatError):
    status_code = 403
