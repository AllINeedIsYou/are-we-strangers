import base64
import binascii
import re

from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import BaseModel, ConfigDict, Field, field_validator

from backend.app.core.push_config import validate_push_endpoint


def decode_key(value: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]+={0,2}", value):
        raise ValueError("Неверный формат ключа push-подписки")
    try:
        return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
    except (ValueError, binascii.Error):
        raise ValueError("Неверный формат ключа push-подписки") from None


class PushUnsubscribeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    endpoint: str = Field(min_length=1, max_length=4096)

    @field_validator("endpoint")
    @classmethod
    def valid_endpoint(cls, value: str):
        return validate_push_endpoint(value)


class PushSubscriptionRequest(PushUnsubscribeRequest):
    p256dh: str = Field(min_length=1, max_length=255)
    auth: str = Field(min_length=1, max_length=255)

    @field_validator("p256dh")
    @classmethod
    def valid_public_key(cls, value: str):
        key = decode_key(value)
        if len(key) != 65 or key[0] != 4:
            raise ValueError("Неверный публичный ключ push-подписки")
        ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), key)
        return base64.urlsafe_b64encode(key).decode().rstrip("=")

    @field_validator("auth")
    @classmethod
    def valid_auth(cls, value: str):
        key = decode_key(value)
        if len(key) != 16:
            raise ValueError("Неверный секрет push-подписки")
        return base64.urlsafe_b64encode(key).decode().rstrip("=")


class PushSubscriptionResponse(BaseModel):
    subscribed: bool


class PushConfigResponse(BaseModel):
    enabled: bool
    public_key: str | None
