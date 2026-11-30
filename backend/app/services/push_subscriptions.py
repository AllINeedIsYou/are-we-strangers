from fastapi import HTTPException
from sqlalchemy import and_, or_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from backend.app.core.security import hash_token
from backend.app.models import Users, WebPushSubscription
from backend.app.schemas.push_subscriptions import (
    PushSubscriptionRequest, PushUnsubscribeRequest, PushSubscriptionResponse,
)
from backend.app.services.auth_sessions import get_active_auth_session


def subscribe_push(session: Session, user: Users, token: str | None, data: PushSubscriptionRequest):
    try:
        auth_session = get_active_auth_session(session, user, token)
        statement = insert(WebPushSubscription).values(
            auth_session_id=auth_session.id, endpoint=data.endpoint,
            endpoint_hash=hash_token(data.endpoint), p256dh=data.p256dh, auth=data.auth,
        )
        statement = statement.on_conflict_do_update(
            index_elements=[WebPushSubscription.endpoint_hash],
            set_={"auth_session_id": auth_session.id, "endpoint": data.endpoint,
                  "p256dh": data.p256dh, "auth": data.auth},
            where=or_(
                WebPushSubscription.auth_session_id == auth_session.id,
                and_(WebPushSubscription.p256dh == data.p256dh,
                     WebPushSubscription.auth == data.auth),
            ),
        ).returning(WebPushSubscription.id)
        subscription_id = session.execute(statement).scalar_one_or_none()
        if subscription_id is None:
            raise HTTPException(status_code=409, detail="Нельзя перенести подписку с другими ключами")
        session.commit()
    except (SQLAlchemyError, HTTPException):
        session.rollback()
        raise
    return PushSubscriptionResponse(subscribed=True)


def get_push_status(session: Session, user: Users, token: str | None, data: PushUnsubscribeRequest):
    auth_session = get_active_auth_session(session, user, token)
    row = session.query(WebPushSubscription.id).filter(
        WebPushSubscription.endpoint_hash == hash_token(data.endpoint),
        WebPushSubscription.auth_session_id == auth_session.id,
    ).first()
    return PushSubscriptionResponse(subscribed=row is not None)


def unsubscribe_push(session: Session, user: Users, token: str | None, data: PushUnsubscribeRequest):
    try:
        auth_session = get_active_auth_session(session, user, token)
        row = session.query(WebPushSubscription).filter(
            WebPushSubscription.endpoint_hash == hash_token(data.endpoint),
            WebPushSubscription.auth_session_id == auth_session.id,
        ).with_for_update().populate_existing().first()
        if row is not None:
            session.delete(row)
        session.commit()
    except (SQLAlchemyError, HTTPException):
        session.rollback()
        raise
    return PushSubscriptionResponse(subscribed=False)
