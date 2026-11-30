from __future__ import annotations
from sqlalchemy.orm import Mapped,mapped_column,relationship
from sqlalchemy import DateTime, func, ForeignKey,Text,false,String,UniqueConstraint
from backend.database.base import Base
from datetime import datetime


class Messages(Base):
    __tablename__ = 'messages'
    __table_args__ = (UniqueConstraint('sender_id', 'client_id', name='uq_messages_sender_client'),)

    id:Mapped[int]=mapped_column(primary_key=True)

    chat_id:Mapped[int]=mapped_column(ForeignKey('chats.id'),index=True)

    sender_id:Mapped[int]=mapped_column(ForeignKey('users.id'),index=True)

    reply_to_id:Mapped[int|None]=mapped_column(ForeignKey('messages.id'))

    pinned_at:Mapped[datetime|None]=mapped_column(DateTime(timezone=True),server_default=None)

    text:Mapped[str]=mapped_column(Text)

    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

    is_read:Mapped[bool]=mapped_column(server_default=false())

    is_edited:Mapped[bool]=mapped_column(server_default=false())

    forwarded_from_name:Mapped[str|None]

    deleted_for_sender:Mapped[bool]=mapped_column(server_default=false())

    deleted_for_recipient: Mapped[bool] = mapped_column(server_default=false())

    client_id: Mapped[str | None] = mapped_column(String(36))
    attachments: Mapped[list["MessageAttachment"]] = relationship(
        back_populates="message", order_by="MessageAttachment.position", lazy="selectin", cascade="all, delete-orphan",
    )

    @property
    def media(self):
        return [item.media_file.response(f"/api/chats/{self.chat_id}/messages/{self.id}/media/{item.media_id}")
                for item in self.attachments]
