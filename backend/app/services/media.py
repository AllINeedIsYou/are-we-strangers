import re
from pathlib import Path
from datetime import datetime, timedelta, timezone

from fastapi import HTTPException
from sqlalchemy import exists, func
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.models import MediaFile, MessageAttachment, MomentAttachment, Users
from backend.app.services.chats import get_chat_for_user
from backend.app.services.media_storage import prepare_media, write_file, remove_file


def clean_filename(name: str | None) -> str:
    name = (name or 'Файл').replace('\\', '/').rsplit('/', 1)[-1]
    return re.sub(r'[\x00-\x1f\x7f]', '', name).strip()[:255] or 'Файл'


def unused_media():
    return (~exists().where(MessageAttachment.media_id == MediaFile.id),
            ~exists().where(MomentAttachment.media_id == MediaFile.id))


def cleanup_pending(session: Session, user_id: int):
    """Only abandoned, unattached uploads are collected; messages/moments keep their files."""
    rows = session.query(MediaFile).filter(MediaFile.uploader_id == user_id,
        MediaFile.created_at < datetime.now(timezone.utc) - timedelta(hours=24), *unused_media(),
    ).with_for_update(skip_locked=True).all()
    keys = [row.storage_key for row in rows]
    for row in rows:
        session.delete(row)
    session.commit()
    for key in keys:
        remove_file(key)


def upload_media(session: Session, user: Users, chat_id: int, content: bytes, kind: str, name: str | None):
    get_chat_for_user(session, user, chat_id)
    owner = user.id
    cleanup_pending(session, owner)
    prepared = prepare_media(content, kind)
    storage_key = None
    try:
        session.refresh(user, with_for_update=True)
        count, total = session.query(func.count(MediaFile.id), func.coalesce(func.sum(MediaFile.size), 0)).filter(
            MediaFile.uploader_id == owner, *unused_media(),
        ).one()
        if count >= 20 or total + len(prepared.content) > 250 * 1024 * 1024:
            raise HTTPException(status_code=429, detail="Слишком много неотправленных файлов. Удали лишние вложения")
        storage_key = write_file(prepared.content, prepared.extension)
        display_name = clean_filename(name)
        if kind != 'file':
            suffix = '.' + prepared.extension
            display_name = (Path(display_name).stem or 'Медиа')[:255-len(suffix)] + suffix
        record = MediaFile(id=storage_key.split('.')[0], uploader_id=owner, chat_id=chat_id,
            storage_key=storage_key, kind=kind, name=display_name, mime=prepared.mime,
            size=len(prepared.content), duration=prepared.duration, width=prepared.width, height=prepared.height)
        session.add(record)
        session.commit()
    except (SQLAlchemyError, HTTPException):
        session.rollback()
        if storage_key:
            try:
                if session.query(MediaFile.id).filter(MediaFile.storage_key == storage_key).first() is None:
                    remove_file(storage_key)
            except SQLAlchemyError:
                session.rollback()
        raise
    return record.response(f"/api/chats/{chat_id}/media/uploads/{record.id}")


def delete_pending(session: Session, user: Users, chat_id: int, media_id: str):
    get_chat_for_user(session, user, chat_id)
    key = None
    try:
        row = session.query(MediaFile).filter(MediaFile.id == media_id, MediaFile.uploader_id == user.id,
            MediaFile.chat_id == chat_id).with_for_update().first()
        if row:
            if session.query(MessageAttachment.id).filter_by(media_id=row.id).first() is not None or session.query(MomentAttachment.id).filter_by(media_id=row.id).first() is not None:
                raise HTTPException(status_code=409, detail="Файл уже прикреплён к сообщению")
            key = row.storage_key
            session.delete(row)
        session.commit()
    except (SQLAlchemyError, HTTPException):
        session.rollback()
        raise
    if key:
        remove_file(key)
