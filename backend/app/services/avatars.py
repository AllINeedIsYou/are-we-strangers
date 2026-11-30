import re
from sqlalchemy import or_
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session
from backend.app.models import Chats, Users
from backend.app.services.media_storage import prepare_media, write_file, remove_file


def save_avatar_file(content: bytes) -> str:
    prepared = prepare_media(content, 'photo', avatar=True)
    return '/api/avatars/' + write_file(prepared.content, 'jpg', 'avatars')


def delete_avatar_file(avatar_url: str) -> None:
    if not re.fullmatch(r'/api/avatars/[a-f0-9]{32}\.jpg', avatar_url):
        raise ValueError('Неверная ссылка на аватар')
    remove_file(avatar_url.rsplit('/', 1)[1], 'avatars')


def set_avatar(session: Session, user: Users, content: bytes | None):
    new_url = save_avatar_file(content) if content is not None else None
    try:
        session.refresh(user, with_for_update=True)
        old_url = user.avatar_url
        user.avatar_url = new_url
        session.commit()
    except SQLAlchemyError:
        session.rollback()
        if new_url:
            # An ambiguous connection failure during commit must not delete a referenced file.
            try:
                referenced = session.query(Users.id).filter(Users.avatar_url == new_url).first()
                if referenced is None:
                    delete_avatar_file(new_url)
            except SQLAlchemyError:
                session.rollback()
        raise
    if old_url and old_url != new_url:
        try:
            delete_avatar_file(old_url)
        except ValueError:
            pass
    return user


def profile_recipients(session: Session, user_id: int):
    recipients = {user_id}
    for first, second in session.query(Chats.first_user_id, Chats.second_user_id).filter(
        or_(Chats.first_user_id == user_id, Chats.second_user_id == user_id),
    ).all():
        recipients.update((first, second))
    return recipients
