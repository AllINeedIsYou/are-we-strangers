from fastapi import APIRouter
from backend.app.api.routes.auth import auth_router
from backend.app.api.routes.messages import message_router
from backend.app.api.routes.users import user_router
from backend.app.api.routes.chats import chats_router
from backend.app.api.routes.ws import ws_router
from backend.app.api.routes.moments import moments_router
from backend.app.api.routes.future_questions import future_questions_router
from backend.app.api.routes.chapters import chapters_router
from backend.app.api.routes.archive import archive_router
from backend.app.api.routes.push import push_router
from backend.app.api.routes.media import media_router



api_router=APIRouter(prefix='/api')

api_router.include_router(auth_router)
api_router.include_router(user_router)
api_router.include_router(chats_router)
api_router.include_router(message_router)
api_router.include_router(ws_router)
api_router.include_router(moments_router)
api_router.include_router(future_questions_router)
api_router.include_router(chapters_router)
api_router.include_router(archive_router)
api_router.include_router(push_router)
api_router.include_router(media_router)
#api_router.include_router()
#api_router.include_router()
#api_router.include_router()
#api_router.include_router()


