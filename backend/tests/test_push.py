"""Push tests use only an in-memory DB and mocked delivery, never application data."""
import base64
import json
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import patch

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from fastapi import FastAPI, HTTPException
from pydantic import ValidationError
from pydantic import SecretStr
from pywebpush import WebPushException, webpush as encrypt_and_send
from requests import Response as HttpResponse
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from backend.app.api.routes.push import push_router
from backend.app.api.routes.messages import message_router
from backend.app.core.push_config import validate_push_endpoint
from backend.app.core.security import hash_token
from backend.app.models import AuthSession, Chats, Messages, MutedChat, Users, WebPushSubscription
from backend.app.schemas.push_subscriptions import PushSubscriptionRequest, PushUnsubscribeRequest
from backend.app.services import web_push
from backend.app.services.push_subscriptions import subscribe_push, unsubscribe_push, get_push_status
from backend.database.base import Base
from backend.database.session import get_session


def keys():
    public = ec.generate_private_key(ec.SECP256R1()).public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint,
    )
    return {"p256dh": base64.urlsafe_b64encode(public).decode().rstrip("="),
            "auth": base64.urlsafe_b64encode(b"a" * 16).decode().rstrip("=")}


class PushTests(unittest.TestCase):
    def setUp(self):
        self.engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
        tables = [Users, AuthSession, Chats, Messages, MutedChat, WebPushSubscription]
        Base.metadata.create_all(self.engine, tables=[model.__table__ for model in tables])
        self.factory = sessionmaker(self.engine)
        config = SimpleNamespace(enabled=True, WEB_PUSH_PUBLIC_KEY="test-public",
                                 WEB_PUSH_PRIVATE_KEY=SecretStr("test-private"), WEB_PUSH_SUBJECT="mailto:test@example.invalid")
        for target in ("backend.app.api.routes.push.push_settings", "backend.app.services.web_push.push_settings"):
            patcher = patch(target, config); patcher.start(); self.addCleanup(patcher.stop)
        self.data = PushSubscriptionRequest(endpoint="https://fcm.googleapis.com/test", **keys())
        with self.factory() as session:
            for ident in (1, 2):
                session.add(Users(id=ident, phone=f"test{ident}", email=f"test{ident}@example.invalid",
                                  name=f"Test {ident}", username=f"@test{ident}", password_hash="test"))
            session.flush()
            for ident, user_id in ((1, 1), (2, 1), (3, 2)):
                session.add(AuthSession(id=ident, user_id=user_id, token_hash=hash_token(f"token{ident}"),
                                       expires_at=datetime.now(timezone.utc) + timedelta(days=1)))
            session.add(Chats(id=1, first_user_id=1, second_user_id=2))
            session.flush()
            session.add(Messages(id=1, chat_id=1, sender_id=1, text="Private test message"))
            session.commit()

    def tearDown(self):
        self.engine.dispose()

    def save(self, token=1, user=1, data=None):
        with self.factory() as session:
            return subscribe_push(session, session.get(Users, user), f"token{token}", data or self.data)

    def test_create_repeat_update_and_transfer(self):
        self.assertTrue(self.save().subscribed)
        with self.factory() as session:
            row = session.query(WebPushSubscription).one()
            initial = (row.id, row.created_at)
        self.save()
        changed = PushSubscriptionRequest(endpoint=self.data.endpoint, **keys())
        self.save(data=changed)
        with self.assertRaises(HTTPException) as caught:
            self.save(token=3, user=2)
        self.assertEqual(caught.exception.status_code, 409)
        self.save(token=3, user=2, data=changed)
        with self.factory() as session:
            row = session.query(WebPushSubscription).one()
            self.assertEqual((row.id, row.created_at), initial)
            self.assertEqual(row.auth_session_id, 3)

    def test_unsubscribe_is_idempotent_and_cannot_remove_another_session(self):
        self.save()
        data = PushUnsubscribeRequest(endpoint=self.data.endpoint)
        with self.factory() as session:
            user = session.get(Users, 1)
            self.assertTrue(get_push_status(session, user, "token1", data).subscribed)
            self.assertFalse(unsubscribe_push(session, user, "token2", data).subscribed)
            self.assertTrue(get_push_status(session, user, "token1", data).subscribed)
            self.assertFalse(unsubscribe_push(session, user, "token1", data).subscribed)
            self.assertFalse(unsubscribe_push(session, user, "token1", data).subscribed)

    def test_revoked_session_cannot_subscribe(self):
        with self.factory() as session:
            session.get(AuthSession, 1).revoked_at = datetime.now(timezone.utc)
            session.commit()
        with self.assertRaises(HTTPException) as caught:
            self.save()
        self.assertEqual(caught.exception.status_code, 401)

    def test_endpoint_and_key_validation(self):
        for endpoint in ("https://127.0.0.1/test", "https://example.com/test", "http://fcm.googleapis.com/test",
                         "https://fcm.googleapis.com:8443/test", "https://@fcm.googleapis.com/test",
                         "https://fcm.googleapis.com.evil.test/test", "https://fcm.googleapis.com/test#",
                         "https://fcm.googleapis.com/\ntest"):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                validate_push_endpoint(endpoint)
        for field in ("p256dh", "auth"):
            values = self.data.model_dump(); values[field] = "invalid"
            with self.assertRaises(ValidationError):
                PushSubscriptionRequest(**values)

    def delivery(self, status=None, after_send=None):
        self.save(token=3, user=2)
        def send(**kwargs):
            if after_send:
                after_send()
            if status:
                raise WebPushException("Test provider failure", response=SimpleNamespace(status_code=status))
        with patch.object(web_push, "SessionLocal", self.factory), patch.object(web_push, "webpush", side_effect=send) as mocked:
            web_push.send_message_push_safely(1)
            return mocked

    def test_delivery_is_recipient_only_and_has_no_message_preview(self):
        self.save(token=1, user=1)
        mocked = self.delivery()
        self.assertEqual(mocked.call_count, 1)
        args = mocked.call_args.kwargs
        payload = json.loads(args["data"])
        self.assertEqual(payload, {"type": "message.created", "user_id": 2, "chat_id": 1, "message_id": 1})
        self.assertNotIn("Private test message", args["data"])
        self.assertEqual(args["timeout"], 5)

    def test_muted_read_deleted_expired_and_revoked_are_not_sent(self):
        for reason in ("muted", "read", "deleted", "expired", "revoked"):
            with self.subTest(reason=reason):
                with self.factory() as session:
                    session.query(MutedChat).delete()
                    message = session.get(Messages, 1)
                    message.is_read = reason == "read"; message.deleted_for_recipient = reason == "deleted"
                    auth = session.get(AuthSession, 3)
                    auth.expires_at = datetime.now(timezone.utc) + timedelta(days=-1 if reason == "expired" else 1)
                    auth.revoked_at = datetime.now(timezone.utc) if reason == "revoked" else None
                    if reason == "muted": session.add(MutedChat(user_id=2, chat_id=1))
                    session.commit()
                if reason in ("expired", "revoked"):
                    with patch.object(web_push, "SessionLocal", self.factory), patch.object(web_push, "webpush") as mocked:
                        web_push.send_message_push_safely(1)
                else: mocked = self.delivery()
                self.assertEqual(mocked.call_count, 0)

    def test_gone_endpoint_removed_but_transient_failure_retained(self):
        for status in (500, 410, 404):
            self.delivery(status)
            with self.factory() as session:
                count = session.query(WebPushSubscription).count()
            self.assertEqual(count, 1 if status == 500 else 0)

    def test_failed_delivery_does_not_remove_subscription_rebound_during_send(self):
        def rebind():
            self.save(token=2, user=1)
        self.delivery(status=410, after_send=rebind)
        with self.factory() as session:
            self.assertEqual(session.query(WebPushSubscription).one().auth_session_id, 2)

    def test_real_encryption_and_vapid_use_no_redirects_or_network(self):
        private = ec.generate_private_key(ec.SECP256R1())
        encoded = base64.urlsafe_b64encode(private.private_numbers().private_value.to_bytes(32, "big")).decode().rstrip("=")
        response = HttpResponse(); response.status_code = 201
        with web_push.PushHttpSession() as http, patch("requests.Session.post", return_value=response) as sent:
            encrypt_and_send(subscription_info={"endpoint": self.data.endpoint, "keys": keys()},
                             data=json.dumps({"chat_id": 1}), vapid_private_key=encoded,
                             vapid_claims={"sub": "mailto:test@example.invalid"}, timeout=5,
                             requests_session=http)
            self.assertFalse(sent.call_args.kwargs["allow_redirects"])
            self.assertIn("Authorization", sent.call_args.kwargs["headers"])
            self.assertNotIn(b'"chat_id"', sent.call_args.kwargs["data"])


class PushRouteTests(PushTests, unittest.IsolatedAsyncioTestCase):
    async def request(self, path, body=None, method="POST", token="token1", expected_user=1):
        app = FastAPI(); app.include_router(push_router, prefix="/api"); app.include_router(message_router, prefix="/api")
        def session():
            with self.factory() as db:
                yield db
        app.dependency_overrides[get_session] = session
        sent = []
        raw = json.dumps(body).encode() if body is not None else b""
        async def receive(): return {"type": "http.request", "body": raw, "more_body": False}
        async def send(message): sent.append(message)
        scope = {"type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": method,
                 "scheme": "http", "path": path, "raw_path": path.encode(), "query_string": b"",
                 "headers": [(b"host", b"test"), (b"content-type", b"application/json"),
                             (b"cookie", f"session_token={token}".encode()), (b"x-push-user", str(expected_user).encode())],
                 "client": ("127.0.0.1", 1), "server": ("test", 80), "root_path": ""}
        await app(scope, receive, send)
        status = next(item["status"] for item in sent if item["type"] == "http.response.start")
        data = b"".join(item.get("body", b"") for item in sent if item["type"] == "http.response.body")
        return status, json.loads(data) if data else None

    async def test_api_subscription_status_delete_and_account_guard(self):
        status, config = await self.request("/api/push/config", method="GET")
        self.assertEqual(status, 200); self.assertTrue(config["enabled"])
        status, data = await self.request("/api/push/subscription", self.data.model_dump())
        self.assertEqual((status, data), (200, {"subscribed": True}))
        status, data = await self.request("/api/push/subscription/status", {"endpoint": self.data.endpoint})
        self.assertEqual((status, data), (200, {"subscribed": True}))
        status, _ = await self.request("/api/push/subscription", self.data.model_dump(), token="token3", expected_user=1)
        self.assertEqual(status, 409)
        status, data = await self.request("/api/push/subscription", {"endpoint": self.data.endpoint}, method="DELETE")
        self.assertEqual((status, data), (200, {"subscribed": False}))
        status, _ = await self.request("/api/push/config", method="GET", token="missing")
        self.assertEqual(status, 401)

    async def test_message_and_forward_run_delivery_after_commit(self):
        def delivered(message_id):
            with self.factory() as session:
                self.assertIsNotNone(session.get(Messages, message_id))
        with patch("backend.app.api.routes.messages.send_message_push_safely", side_effect=delivered) as delivery:
            status, message = await self.request("/api/chats/1/messages", {"text": "Test send"})
            self.assertEqual(status, 201)
            delivery.assert_called_once_with(message["id"])
            delivery.reset_mock()
            status, copies = await self.request("/api/chats/1/messages/forward", {"source_chat_id": 1, "message_ids": [message["id"]]})
            self.assertEqual(status, 201)
            delivery.assert_called_once_with(copies[0]["id"])
