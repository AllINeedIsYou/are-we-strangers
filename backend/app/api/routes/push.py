from typing import Annotated

from fastapi import APIRouter, Cookie, Depends, Header, HTTPException, Response

from backend.app.api.dependencies import CurrentUser
from backend.app.core.push_config import push_settings
from backend.app.schemas.push_subscriptions import (
    PushConfigResponse, PushSubscriptionRequest, PushSubscriptionResponse, PushUnsubscribeRequest,
)
from backend.app.services.push_subscriptions import subscribe_push, unsubscribe_push, get_push_status
from backend.database.session import SessionDep
from backend.app.models import Users

push_router = APIRouter(prefix="/push", tags=["Push-уведомления"])
SessionToken = Annotated[str | None, Cookie()]


def require_push_user(user: CurrentUser, x_push_user: Annotated[int, Header(gt=0)]):
    if user.id != x_push_user:
        raise HTTPException(status_code=409, detail="Аккаунт изменился. Обнови страницу")
    return user


PushUser = Annotated[Users, Depends(require_push_user)]


@push_router.get("/config", response_model=PushConfigResponse)
def get_push_config(user: PushUser, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return PushConfigResponse(enabled=push_settings.enabled,
                              public_key=push_settings.WEB_PUSH_PUBLIC_KEY if push_settings.enabled else None)


@push_router.post("/subscription", response_model=PushSubscriptionResponse)
def subscribe(session: SessionDep, user: PushUser, data: PushSubscriptionRequest,
              session_token: SessionToken = None):
    if not push_settings.enabled:
        raise HTTPException(status_code=503, detail="Push-уведомления пока не настроены на сервере")
    return subscribe_push(session, user, session_token, data)


@push_router.post("/subscription/status", response_model=PushSubscriptionResponse)
def status(session: SessionDep, user: PushUser, data: PushUnsubscribeRequest,
           session_token: SessionToken = None):
    return get_push_status(session, user, session_token, data)


@push_router.delete("/subscription", response_model=PushSubscriptionResponse)
def unsubscribe(session: SessionDep, user: PushUser, data: PushUnsubscribeRequest,
                session_token: SessionToken = None):
    return unsubscribe_push(session, user, session_token, data)
