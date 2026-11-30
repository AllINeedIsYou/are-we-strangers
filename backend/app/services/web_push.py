import json
import logging
from datetime import datetime, timezone

from pywebpush import WebPushException, webpush
from requests import Session as HttpSession

from backend.app.core.push_config import push_settings, validate_push_endpoint
from backend.app.models import AuthSession, Chats, Messages, MutedChat, WebPushSubscription
from backend.database.session import SessionLocal

logger = logging.getLogger(__name__)


class PushHttpSession(HttpSession):
    def post(self, url, **kwargs):
        validate_push_endpoint(url)
        kwargs["allow_redirects"] = False
        return super().post(url, **kwargs)


def send_message_push_safely(message_id: int):
    """Runs after message commit in a background task, using its own DB session."""
    if not push_settings.enabled:
        return
    try:
        with SessionLocal() as session:
            message = session.get(Messages, message_id)
            if message is None or message.is_read or message.deleted_for_recipient:
                return
            chat = session.get(Chats, message.chat_id)
            if chat is None:
                return
            recipient_id = chat.second_user_id if chat.first_user_id == message.sender_id else chat.first_user_id
            subscriptions = session.query(WebPushSubscription.id).join(
                AuthSession, AuthSession.id == WebPushSubscription.auth_session_id,
            ).filter(AuthSession.user_id == recipient_id).all()
            for (subscription_id,) in subscriptions:
                # Re-check before each device: mute/logout/read may happen while another provider responds.
                subscription = session.query(WebPushSubscription).join(
                    AuthSession, AuthSession.id == WebPushSubscription.auth_session_id,
                ).filter(
                    WebPushSubscription.id == subscription_id,
                    AuthSession.user_id == recipient_id,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.expires_at > datetime.now(timezone.utc),
                ).populate_existing().first()
                if subscription is None:
                    continue
                session.refresh(message)
                if message.is_read or message.deleted_for_recipient or session.query(MutedChat.id).filter(
                    MutedChat.user_id == recipient_id, MutedChat.chat_id == chat.id,
                ).first() is not None:
                    return
                try:
                    validate_push_endpoint(subscription.endpoint)
                except ValueError:
                    continue
                # No message text, sender, email, or session token goes into the push payload.
                payload = {"type": "message.created", "user_id": recipient_id,
                           "chat_id": chat.id, "message_id": message.id}
                identity = {"id": subscription.id, "auth_session_id": subscription.auth_session_id,
                            "p256dh": subscription.p256dh, "auth": subscription.auth}
                # Release the read transaction before the network request.
                info = {"endpoint": subscription.endpoint,
                        "keys": {"p256dh": subscription.p256dh, "auth": subscription.auth}}
                session.rollback()
                try:
                    with PushHttpSession() as http:
                        webpush(subscription_info=info, data=json.dumps(payload),
                                vapid_private_key=push_settings.WEB_PUSH_PRIVATE_KEY.get_secret_value(),
                                vapid_claims={"sub": push_settings.WEB_PUSH_SUBJECT},
                                ttl=300, timeout=5, requests_session=http)
                except WebPushException as error:
                    status = error.response.status_code if error.response is not None else None
                    if status in (404, 410):
                        # Do not remove a subscription re-bound/re-keyed during delivery.
                        session.query(WebPushSubscription).filter_by(**identity).delete(synchronize_session=False)
                        session.commit()
                    else:
                        logger.warning("Push provider rejected delivery (status=%s)", status)
                except Exception:
                    # A provider failure must not turn a committed message into a failed HTTP request.
                    logger.warning("Push delivery failed")
    except Exception:
        logger.warning("Could not prepare push delivery")
