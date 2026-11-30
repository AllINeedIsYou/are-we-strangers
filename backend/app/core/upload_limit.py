from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse


class UploadLimitMiddleware:
    """Cap multipart bytes before they can fill the parser's temporary storage."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        path = scope.get('path', '')
        if scope['type'] != 'http' or scope.get('method') != 'POST' or not (path.endswith('/media') or path == '/api/user/me/avatar'):
            return await self.app(scope, receive, send)
        limit = (6 if path.endswith('/avatar') else 51) * 1024 * 1024
        headers = dict(scope.get('headers', []))
        try:
            length = int(headers.get(b'content-length', b'0'))
        except ValueError:
            return await JSONResponse({'detail': 'Некорректный размер запроса'}, status_code=400)(scope, receive, send)
        if length > limit:
            return await JSONResponse({'detail': 'Файл слишком большой'}, status_code=413)(scope, receive, send)
        count = 0
        async def capped():
            nonlocal count
            message = await receive()
            count += len(message.get('body', b''))
            if count > limit:
                raise HTTPException(status_code=413, detail='Файл слишком большой')
            return message
        return await self.app(scope, capped, send)
