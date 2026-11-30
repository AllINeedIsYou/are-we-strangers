from __future__ import annotations
from sqlalchemy.orm import Mapped,mapped_column,relationship
from sqlalchemy import DateTime, func, ForeignKey,String,Text
from backend.database.base import Base
from datetime import datetime

class Moments(Base):
    __tablename__ = "moments"

    id:Mapped[int]=mapped_column(primary_key=True)

    chat_id:Mapped[int]=mapped_column(ForeignKey('chats.id'),index=True)

    author_id: Mapped[int] = mapped_column(ForeignKey('users.id'),index=True)

    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())

    reason:Mapped[str]=mapped_column(String(1000))

    response:Mapped[str|None]=mapped_column(String(500),server_default=None)


class MessagesForMoments(Base):
    __tablename__ = "messagesformoments"

    id:Mapped[int]=mapped_column(primary_key=True)

    moments_id:Mapped[int]=mapped_column(ForeignKey('moments.id'),index=True)

    author_name: Mapped[str] = mapped_column(String(40))

    source_message_id:Mapped[int]

    message_created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True))

    text: Mapped[str] = mapped_column(Text)

    moment: Mapped[Moments] = relationship(lazy="joined")
    attachments: Mapped[list["MomentAttachment"]] = relationship(
        back_populates="copy", order_by="MomentAttachment.position", lazy="selectin", cascade="all, delete-orphan",
    )

    @property
    def media(self):
        return [item.media_file.response(
            f"/api/chats/{self.moment.chat_id}/moments/{self.moments_id}/messages/{self.id}/media/{item.media_id}")
            for item in self.attachments]








