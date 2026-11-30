import re
from typing import Annotated, Literal

from anyio import from_thread
from fastapi import APIRouter, Depends, File, Form, Header, HTTPException, Query, Request, Response, UploadFile
from starlette.responses import FileResponse

from backend.app.api.dependencies import CurrentUser
from backend.app.core.connections import connection_manager
from backend.app.core.media_config import MAX_AVATAR_BYTES, MAX_UPLOAD_BYTES, media_settings
from backend.app.models import MediaFile, MessageAttachment, MomentAttachment, Messages, MessagesForMoments, Moments, Users
from backend.app.schemas.media import MediaKind, MediaResponse
from backend.app.schemas.user import UserResponse
from backend.app.services.avatars import set_avatar, profile_recipients
from backend.app.services.chats import get_chat_for_user
from backend.app.services.media import delete_pending, unused_media, upload_media
from backend.app.services.media_storage import storage_path, upload_slot
from backend.app.services.message_visibility import message_visible_to
from backend.database.session import SessionDep

media_router = APIRouter(tags=["Медиа"])


def expected_user(user: CurrentUser, x_media_user: Annotated[int, Header(gt=0)]):
    if user.id != x_media_user:
        raise HTTPException(status_code=409, detail="Аккаунт изменился. Обнови страницу")
    return user


MediaUser = Annotated[Users, Depends(expected_user)]


def file_response(record: MediaFile, download: bool = False, byte_range: str | None = None):
    if media_settings.AWS_MEDIA_BACKEND == 's3':
        from backend.app.services import object_storage
        return object_storage.response(record.storage_key, record.mime, record.name,
            'attachment' if record.kind == 'file' or download else 'inline', byte_range=byte_range)
    path = storage_path(record.storage_key)
    if not path.is_file():
        raise HTTPException(status_code=404, detail="Файл не найден")
    return FileResponse(path, media_type=record.mime,
        filename=record.name,
        content_disposition_type='attachment' if record.kind == 'file' or download else 'inline',
        headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@media_router.post('/user/me/avatar', response_model=UserResponse)
def upload_avatar(session: SessionDep, user: MediaUser, file: Annotated[UploadFile, File()]):
    with upload_slot():
        updated = set_avatar(session, user, file.file.read(MAX_AVATAR_BYTES + 1))
    for recipient in profile_recipients(session, user.id):
        from_thread.run(connection_manager.send_to_user, recipient, {"type": "profile.updated", "user_id": user.id})
    return updated


@media_router.delete('/user/me/avatar', response_model=UserResponse)
def remove_avatar(session: SessionDep, user: MediaUser):
    updated = set_avatar(session, user, None)
    for recipient in profile_recipients(session, user.id):
        from_thread.run(connection_manager.send_to_user, recipient, {"type": "profile.updated", "user_id": user.id})
    return updated


@media_router.get('/avatars/{filename}')
def get_avatar(filename: str, session: SessionDep, user: CurrentUser):
    if not re.fullmatch(r'[a-f0-9]{32}\.jpg', filename):
        raise HTTPException(status_code=404)
    if session.query(Users.id).filter(Users.avatar_url == f'/api/avatars/{filename}').first() is None:
        raise HTTPException(status_code=404)
    if media_settings.AWS_MEDIA_BACKEND == 's3':
        from backend.app.services import object_storage
        return object_storage.response(filename, 'image/jpeg', folder='avatars')
    path = storage_path(filename, 'avatars')
    if not path.is_file():
        raise HTTPException(status_code=404)
    return FileResponse(path, media_type='image/jpeg', headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


@media_router.post('/chats/{chat_id}/media', response_model=MediaResponse, status_code=201)
def upload(session: SessionDep, user: MediaUser, chat_id: int, file: Annotated[UploadFile, File()], kind: Annotated[MediaKind, Form()]):
    with upload_slot():
        return upload_media(session, user, chat_id, file.file.read(MAX_UPLOAD_BYTES + 1), kind, file.filename)


@media_router.delete('/chats/{chat_id}/media/uploads/{media_id}', status_code=204)
def discard(session: SessionDep, user: MediaUser, chat_id: int, media_id: str):
    delete_pending(session, user, chat_id, media_id)
    return Response(status_code=204)


@media_router.get('/chats/{chat_id}/media/uploads/{media_id}')
def pending(request: Request, session: SessionDep, user: CurrentUser, chat_id: int, media_id: str):
    get_chat_for_user(session, user, chat_id)
    record = session.query(MediaFile).filter(MediaFile.id == media_id, MediaFile.chat_id == chat_id,
        MediaFile.uploader_id == user.id, *unused_media()).first()
    if record is None:
        raise HTTPException(status_code=404)
    return file_response(record, byte_range=request.headers.get('range'))


@media_router.get('/chats/{chat_id}/messages/{message_id}/media/{media_id}')
def message_file(request: Request, session: SessionDep, user: CurrentUser, chat_id: int, message_id: int, media_id: str, download: bool = False):
    get_chat_for_user(session, user, chat_id)
    attachment = session.query(MessageAttachment).join(Messages).filter(Messages.id == message_id,
        Messages.chat_id == chat_id, message_visible_to(user.id), MessageAttachment.media_id == media_id).first()
    if attachment is None:
        raise HTTPException(status_code=404)
    return file_response(attachment.media_file, download, request.headers.get('range'))


@media_router.get('/chats/{chat_id}/moments/{moment_id}/messages/{copy_id}/media/{media_id}')
def moment_file(request: Request, session: SessionDep, user: CurrentUser, chat_id: int, moment_id: int, copy_id: int, media_id: str, download: bool = False):
    get_chat_for_user(session, user, chat_id)
    attachment = session.query(MomentAttachment).join(MessagesForMoments).join(Moments).filter(
        Moments.id == moment_id, Moments.chat_id == chat_id, MessagesForMoments.id == copy_id,
        MomentAttachment.media_id == media_id).first()
    if attachment is None:
        raise HTTPException(status_code=404)
    return file_response(attachment.media_file, download, request.headers.get('range'))


@media_router.get('/chats/{chat_id}/media')
def gallery(session: SessionDep, user: CurrentUser, chat_id: int,
            kind: Literal['media', 'files', 'voice', 'gif', 'links'] = 'media', before_id: Annotated[int | None, Query(gt=0)] = None):
    get_chat_for_user(session, user, chat_id)
    if kind == 'links':
        query = session.query(Messages).filter(Messages.chat_id == chat_id, message_visible_to(user.id),
            Messages.text.icontains('http'))
        if before_id is not None:
            query = query.filter(Messages.id < before_id)
        rows = query.order_by(Messages.id.desc()).limit(51).all()
        items = [{"message_id": row.id, "links": [url.rstrip('.,!?;') for url in re.findall(r'https?://[^\s<>]+', row.text, re.IGNORECASE)], "created_at": row.created_at} for row in rows[:50]]
        return {"items": items, "next_before_id": rows[49].id if len(rows) > 50 else None}
    query = session.query(MessageAttachment).join(Messages).join(MediaFile).filter(Messages.chat_id == chat_id, message_visible_to(user.id))
    if kind == 'media':
        query = query.filter(MediaFile.kind.in_(['photo', 'video', 'circle']), MediaFile.mime != 'image/gif')
    elif kind == 'gif':
        query = query.filter(MediaFile.mime == 'image/gif')
    else:
        query = query.filter(MediaFile.kind == ('file' if kind == 'files' else 'voice'))
    if before_id is not None:
        query = query.filter(MessageAttachment.id < before_id)
    rows = query.order_by(MessageAttachment.id.desc()).limit(51).all()
    items = [{"attachment_id": row.id, "message_id": row.message_id, "created_at": row.message.created_at,
              "media": row.media_file.response(f'/api/chats/{chat_id}/messages/{row.message_id}/media/{row.media_id}')} for row in rows[:50]]
    return {"items": items, "next_before_id": rows[49].id if len(rows) > 50 else None}
