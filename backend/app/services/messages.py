from datetime import datetime,timezone
from sqlalchemy import or_
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session
from backend.app.models import Users,Messages,MediaFile,MessageAttachment
from backend.app.schemas.messages import CreateMessageRequest, ReadMessagesRequest, EditMessageRequest, \
    DeleteMessagesRequest
from backend.app.services.chats import get_chat_for_user
from fastapi import HTTPException
from backend.app.services.message_visibility import message_visible_to

def _existing_send(session: Session, user_id: int, chat_id: int, data: CreateMessageRequest):
    if data.client_id is None:
        return None
    existing = session.query(Messages).filter(Messages.sender_id == user_id, Messages.client_id == str(data.client_id)).first()
    if existing is None:
        return None
    if (existing.chat_id != chat_id or existing.text != data.text or existing.reply_to_id != data.reply_to_id
            or [item.media_id for item in existing.attachments] != data.attachment_ids):
        raise HTTPException(status_code=409, detail="Этот идентификатор отправки уже использован для другого сообщения")
    existing._created_now = False
    return existing


def create_message(session: Session, user: Users, chat_id: int, data: CreateMessageRequest):
    owner = user.id
    try:
        get_chat_for_user(session, user, chat_id)
        existing = _existing_send(session, owner, chat_id, data)
        if existing is not None:
            return existing
        if data.reply_to_id is not None:
            reply = session.query(Messages).filter(Messages.chat_id == chat_id, Messages.id == data.reply_to_id,
                                                   message_visible_to(owner)).first()
            if reply is None:
                raise HTTPException(status_code=404, detail="Сообщение не найдено")
        uploads = session.query(MediaFile).filter(MediaFile.id.in_(data.attachment_ids),
            MediaFile.uploader_id == owner, MediaFile.chat_id == chat_id).order_by(MediaFile.id).with_for_update().all() if data.attachment_ids else []
        # A simultaneous retry may have committed while we waited for the upload locks.
        existing = _existing_send(session, owner, chat_id, data)
        if existing is not None:
            session.commit()
            return existing
        if len(uploads) != len(data.attachment_ids):
            raise HTTPException(status_code=404, detail="Вложение не найдено или принадлежит другому чату")
        if data.attachment_ids and session.query(MessageAttachment.id).filter(MessageAttachment.media_id.in_(data.attachment_ids)).first() is not None:
            raise HTTPException(status_code=409, detail="Вложение уже отправлено")
        message = Messages(chat_id=chat_id, sender_id=owner, text=data.text, reply_to_id=data.reply_to_id,
                           client_id=str(data.client_id) if data.client_id else None)
        by_id = {item.id: item for item in uploads}
        message.attachments = [MessageAttachment(media_file=by_id[ident], position=position)
                               for position, ident in enumerate(data.attachment_ids)]
        session.add(message)
        session.commit()
        session.refresh(message)
        message._created_now = True
        return message
    except IntegrityError:
        session.rollback()
        existing = _existing_send(session, owner, chat_id, data)
        if existing is not None:
            return existing
        raise
    except (SQLAlchemyError, HTTPException):
        session.rollback()
        raise

def get_chat_messages(session:Session,user:Users,chat_id:int,limit:int=50,before_id: int | None = None,after_id: int | None = None):
    chat = get_chat_for_user(session, user, chat_id)
    messages=session.query(Messages).filter(Messages.chat_id==chat.id,message_visible_to(user.id))
    if (before_id is not None) and (after_id is not None):
        raise HTTPException(status_code=422)

    if (before_id is None) and (after_id is None):
        messages=messages.order_by(Messages.id.desc()).limit(limit).all()
        messages.reverse()

    if before_id is not None:
        messages=messages.filter(Messages.id<before_id).order_by(Messages.id.desc()).limit(limit).all()
        messages.reverse()

    if after_id is not None:
        messages = messages.filter(Messages.id > after_id).order_by(Messages.id.asc()).limit(limit).all()



    return messages

def mark_messages_read(session:Session,user:Users,chat_id:int,data:ReadMessagesRequest):
    chat=get_chat_for_user(session, user, chat_id)

    list_messages_id=data.message_ids
    changed_messages_id=[]
    try:
        messages = session.query(Messages).filter(Messages.chat_id == chat.id,
                                                  message_visible_to(user.id),
                                                  Messages.sender_id != user.id,
                                                  Messages.is_read.is_(False),
                                                  Messages.id.in_(list_messages_id)).with_for_update().all()
        for message in messages:
            message.is_read=True
            changed_messages_id.append(message.id)

        session.commit()

    except SQLAlchemyError:
        session.rollback()
        raise

    return chat,changed_messages_id

def edit_message(session:Session,user:Users,chat_id:int,message_id:int,data:EditMessageRequest):
    chat=get_chat_for_user(session, user, chat_id)
    try:
        message=session.query(Messages).filter(Messages.chat_id==chat_id,Messages.id==message_id,message_visible_to(user.id)).with_for_update().first()
        if not message:
            raise HTTPException(status_code=404,detail='Сообщение не найдено')
        if message.sender_id!=user.id:
            raise HTTPException(status_code=403, detail='Редактировать сообщение может только автор')


        if not data.text.strip() and not message.attachments:
            raise HTTPException(status_code=422, detail='Добавь текст или вложение')
        changed=False
        if message.text!=data.text:
            message.text=data.text
            message.is_edited=True
            changed=True

            session.commit()

        else:
            return chat,message,changed

    except (SQLAlchemyError, HTTPException):
        session.rollback()
        raise

    return chat,message,changed

def delete_messages(session:Session,user:Users,chat_id:int,data:DeleteMessagesRequest):
    chat=get_chat_for_user(session, user, chat_id)
    try:

        messages=session.query(Messages).filter(Messages.chat_id==chat_id,Messages.id.in_(data.message_ids)).order_by(Messages.id).with_for_update().all()
        changed_message_ids=[]
        for message in messages:
            if data.scope=='self':

                if message.sender_id==user.id:
                    if not message.deleted_for_sender:
                        message.deleted_for_sender=True
                        changed_message_ids.append(message.id)
                else:
                    if not message.deleted_for_recipient:
                        message.deleted_for_recipient = True
                        changed_message_ids.append(message.id)

            elif data.scope == 'everyone':
                if not (message.deleted_for_recipient and message.deleted_for_sender):
                    message.deleted_for_sender = True
                    message.deleted_for_recipient = True
                    changed_message_ids.append(message.id)

        session.commit()

    except SQLAlchemyError:
        session.rollback()
        raise
    return chat, changed_message_ids

def pin_message(session:Session,user:Users,chat_id:int, message_id:int):
    chat=get_chat_for_user(session, user, chat_id)
    message=session.query(Messages).filter(Messages.id==message_id,Messages.chat_id==chat.id,message_visible_to(user.id)).first()
    if message is None:
        raise HTTPException(status_code=404,detail="Сообщение не найдено")
    try:
        if message.pinned_at is not None:
            return chat,False

        now = datetime.now(timezone.utc)
        message.pinned_at=now
        session.commit()

    except SQLAlchemyError:
        session.rollback()
        raise

    session.refresh(message)
    return chat,True

def unpin_message(session:Session,user:Users,chat_id:int, message_id:int):
    chat=get_chat_for_user(session, user, chat_id)
    message=session.query(Messages).filter(Messages.id==message_id,Messages.chat_id==chat.id,message_visible_to(user.id)).first()
    if message is None:
        raise HTTPException(status_code=404,detail="Сообщение не найдено")
    try:
        if message.pinned_at==None:
            return chat,False
        else:
                message.pinned_at = None
                session.commit()
    except SQLAlchemyError:
        session.rollback()
        raise

    session.refresh(message)
    return chat,True


def get_pinned_messages(session:Session,user:Users,chat_id:int):
    chat = get_chat_for_user(session, user, chat_id)
    message_list=session.query(Messages).filter(Messages.chat_id==chat_id,message_visible_to(user.id),Messages.pinned_at.isnot(None)).order_by(Messages.pinned_at.desc()).all()
    return message_list

def forward_messages(session:Session,user:Users,chat_id:int,source_chat_id:int,message_ids:list[int]):
    chat=get_chat_for_user(session, user, chat_id) #кому
    source_chat=get_chat_for_user(session, user, source_chat_id)#откуда

    messages=session.query(Messages).filter(Messages.id.in_(message_ids), message_visible_to(user.id),Messages.chat_id==source_chat_id).order_by(Messages.id.asc()).all()
    if len(set(message_ids))!=len(messages):
        raise HTTPException(status_code=404)

    try:
        list_of_copy_message=[]
        for message in messages:

            if message.forwarded_from_name is not None:
                name_for_forwarded_from_name =message.forwarded_from_name
            else:
                author=session.get(Users,message.sender_id)
                name_for_forwarded_from_name=author.name

            copy_message=Messages(
                chat_id=chat.id,
                sender_id=user.id,
                text=message.text,
                reply_to_id=None,
                forwarded_from_name=name_for_forwarded_from_name
            )
            copy_message.attachments = [MessageAttachment(media_file=item.media_file, position=index)
                                        for index, item in enumerate(message.attachments)]
            session.add(copy_message)
            list_of_copy_message.append(copy_message)
        session.commit()

    except SQLAlchemyError:
        session.rollback()
        raise
    return list_of_copy_message

def search_chat_messages(session:Session,q:str,user:Users,chat_id:int,before_id:int|None=None):
    chat=get_chat_for_user(session, user, chat_id)
    q=q.strip()
    if (not q) or len(q)>256:
        raise HTTPException(status_code=422)
    messages=session.query(Messages).filter(Messages.chat_id==chat.id,message_visible_to(user.id),or_(Messages.text.icontains(q,autoescape=True),
        Messages.attachments.any(MessageAttachment.media_file.has(MediaFile.name.icontains(q,autoescape=True)))))
    if before_id is not None:
        messages=messages.filter(Messages.id<before_id)
    messages=messages.order_by(Messages.id.desc()).limit(50).all()
    return messages

def get_message_context(session:Session,user:Users,chat_id:int,message_id:int):
    chat=get_chat_for_user(session, user, chat_id)
    message=session.query(Messages).filter(Messages.id==message_id,Messages.chat_id==chat.id,message_visible_to(user.id)).first()
    if message is None:
        raise HTTPException(status_code=404)

    messages_before=session.query(Messages).filter(Messages.chat_id==chat.id,Messages.id<message.id,message_visible_to(user.id)).order_by(Messages.id.desc()).limit(50).all()
    messages_after=session.query(Messages).filter(Messages.chat_id==chat.id,Messages.id>message.id,message_visible_to(user.id)).order_by(Messages.id.asc()).limit(50).all()
    messages_before.reverse()

    response=messages_before+[message]+messages_after
    return response
