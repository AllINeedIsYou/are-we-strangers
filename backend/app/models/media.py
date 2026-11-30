from __future__ import annotations

from datetime import datetime
from sqlalchemy import BigInteger, CheckConstraint, DateTime, Float, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.orm import Mapped, mapped_column, relationship
from backend.database.base import Base


class MediaFile(Base):
    __tablename__ = "media_files"
    __table_args__ = (CheckConstraint("kind IN ('photo','file','voice','video','circle')", name="ck_media_files_kind"),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    uploader_id: Mapped[int] = mapped_column(ForeignKey("users.id"), index=True)
    chat_id: Mapped[int] = mapped_column(ForeignKey("chats.id"), index=True)
    storage_key: Mapped[str] = mapped_column(String(80), unique=True)
    kind: Mapped[str] = mapped_column(String(12))
    name: Mapped[str] = mapped_column(String(255))
    mime: Mapped[str] = mapped_column(String(128))
    size: Mapped[int] = mapped_column(BigInteger)
    duration: Mapped[float | None] = mapped_column(Float)
    width: Mapped[int | None]
    height: Mapped[int | None]
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())

    def response(self, url: str):
        return {"id": self.id, "kind": self.kind, "name": self.name, "mime": self.mime,
                "size": self.size, "duration": self.duration, "width": self.width, "height": self.height, "url": url}


class MessageAttachment(Base):
    __tablename__ = "message_attachments"
    __table_args__ = (
        UniqueConstraint("message_id", "position", name="uq_message_attachment_position"),
        UniqueConstraint("message_id", "media_id", name="uq_message_attachment_media"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    message_id: Mapped[int] = mapped_column(ForeignKey("messages.id"), index=True)
    media_id: Mapped[str] = mapped_column(ForeignKey("media_files.id"), index=True)
    position: Mapped[int]
    media_file: Mapped[MediaFile] = relationship(lazy="joined")
    message: Mapped["Messages"] = relationship(back_populates="attachments")


class MomentAttachment(Base):
    __tablename__ = "moment_attachments"
    __table_args__ = (UniqueConstraint("copy_id", "position", name="uq_moment_attachment_position"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    copy_id: Mapped[int] = mapped_column(ForeignKey("messagesformoments.id"), index=True)
    media_id: Mapped[str] = mapped_column(ForeignKey("media_files.id"), index=True)
    position: Mapped[int]
    media_file: Mapped[MediaFile] = relationship(lazy="joined")
    copy: Mapped["MessagesForMoments"] = relationship(back_populates="attachments")
