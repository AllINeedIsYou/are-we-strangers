from typing import Annotated,Literal

from pydantic import BaseModel, Field,model_validator,ConfigDict
import re
from datetime import datetime
from uuid import UUID
from backend.app.schemas.media import MediaResponse


class CreateMessageRequest(BaseModel):
    text:str=Field(default="", max_length=4096)
    reply_to_id:int|None=Field(gt=0,default=None)
    attachment_ids:list[str]=Field(default_factory=list,max_length=10)
    client_id:UUID|None=None

    @model_validator(mode="after")
    def valid_content(self):
        if not self.text.strip() and not self.attachment_ids:
            raise ValueError("Добавь текст или вложение")
        if len(set(self.attachment_ids)) != len(self.attachment_ids):
            raise ValueError("Вложения не должны повторяться")
        if any(not re.fullmatch(r"[a-f0-9]{32}", ident) for ident in self.attachment_ids):
            raise ValueError("Неверный идентификатор вложения")
        return self

class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id:int
    chat_id:int
    sender_id:int
    text:str
    created_at:datetime
    is_read:bool
    is_edited:bool
    reply_to_id:int|None
    forwarded_from_name:str|None=None
    media:list[MediaResponse]=Field(default_factory=list)


class ReadMessagesRequest(BaseModel):
    message_ids:list[Annotated[int,Field(gt=0)]]=Field(min_length=1,max_length=100)


class ReadMessagesResponse(BaseModel):
    reader_id:int
    chat_id:int
    message_ids:list[Annotated[int,Field(gt=0)]]=Field(max_length=100)


class EditMessageRequest(BaseModel):
    text:str=Field(max_length=4096)


class DeleteMessagesRequest(BaseModel):
    message_ids:list[Annotated[int,Field(gt=0)]]=Field(min_length=1,max_length=100)
    scope:Literal["self", "everyone"]

class DeleteMessagesResponse(BaseModel):
    actor_id:int
    chat_id:int
    message_ids: list[Annotated[int, Field(gt=0)]] = Field(max_length=100)
    scope:Literal["self", "everyone"]


class ForwardMessagesRequest(BaseModel):
    message_ids: list[Annotated[int, Field(gt=0)]] = Field(min_length=1, max_length=100)
    source_chat_id:int=Field(gt=0)
