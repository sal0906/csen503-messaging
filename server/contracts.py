from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field


class SendMessage(BaseModel):
    client_message_id: UUID
    conversation_id: int = Field(gt=0)
    text: str = Field(min_length=1, max_length=4000)


class Message(SendMessage):
    message_id: int
    sender_id: int
    created_at: datetime


class MessageBatch(BaseModel):
    messages: list[Message]


class WsSend(BaseModel):
    type: Literal["send"]
    message: SendMessage


class WsSync(BaseModel):
    type: Literal["sync"]
    after: int = Field(ge=0)
