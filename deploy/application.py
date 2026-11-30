import hmac
import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import HTTPException, Request
from fastapi.staticfiles import StaticFiles
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException

from backend.main import app

logger = logging.getLogger(__name__)
previous_lifespan = app.router.lifespan_context


@asynccontextmanager
async def lifespan(application):
    async with previous_lifespan(application):
        bot = None
        if os.environ.get('TELEGRAM_WEBHOOK_ENABLED') == 'true':
            from aiogram import Bot, Dispatcher
            from backend.app.bot.verification import router
            from backend.app.core.telegram_config import telegram_settings
            secret = os.environ.get('TELEGRAM_WEBHOOK_SECRET', '')
            if len(secret) < 32:
                raise RuntimeError('A Telegram webhook secret of at least 32 characters is required')
            bot = Bot(token=telegram_settings.TELEGRAM_BOT_TOKEN.get_secret_value())
            dispatcher = Dispatcher()
            dispatcher.include_router(router)
            try:
                await bot.set_webhook(url=os.environ['PUBLIC_BASE_URL'] + '/api/telegram/webhook',
                                      secret_token=secret, allowed_updates=['message'], drop_pending_updates=False)
            except Exception as error:
                await bot.session.close()
                logger.error('Telegram webhook setup failed (%s)', type(error).__name__)
                raise RuntimeError('Telegram webhook setup failed') from None
            application.state.telegram_bot = bot
            application.state.telegram_dispatcher = dispatcher
        try:
            yield
        finally:
            if bot:
                await bot.session.close()


app.router.lifespan_context = lifespan


@app.get('/healthz', include_in_schema=False)
def health():
    return {'status': 'ok'}


@app.post('/api/telegram/webhook', include_in_schema=False)
async def telegram_webhook(request: Request):
    expected = os.environ.get('TELEGRAM_WEBHOOK_SECRET', '')
    supplied = request.headers.get('x-telegram-bot-api-secret-token', '')
    if not expected or not hmac.compare_digest(supplied, expected) or not hasattr(request.app.state, 'telegram_bot'):
        raise HTTPException(status_code=404)
    try:
        size = int(request.headers.get('content-length', '0'))
    except ValueError:
        raise HTTPException(status_code=400) from None
    if size > 1024 * 1024:
        raise HTTPException(status_code=413)
    from aiogram.types import Update
    try:
        body = await request.body()
        if len(body) > 1024 * 1024:
            raise HTTPException(status_code=413)
        update = Update.model_validate_json(body, context={'bot': request.app.state.telegram_bot})
    except (ValueError, ValidationError):
        raise HTTPException(status_code=400, detail='Invalid Telegram update') from None
    await request.app.state.telegram_dispatcher.feed_update(request.app.state.telegram_bot, update)
    return {'ok': True}


class FrontendFiles(StaticFiles):
    async def get_response(self, path, scope):
        if path.startswith(('api/', '__dev__/')) or path in {'api', '__dev__'}:
            raise StarletteHTTPException(status_code=404)
        try:
            response = await super().get_response(path, scope)
        except StarletteHTTPException as error:
            if error.status_code != 404 or '.' in Path(path).name:
                raise
            response = await super().get_response('index.html', scope)
        if path.endswith('push-sw.js') or response.headers.get('content-type', '').startswith('text/html'):
            response.headers['Cache-Control'] = 'no-cache'
        response.headers['X-Content-Type-Options'] = 'nosniff'
        return response


app.mount('/', FrontendFiles(directory=Path(__file__).resolve().parents[1] / 'frontend/dist', html=True), name='frontend')
