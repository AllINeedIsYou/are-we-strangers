from fastapi import FastAPI
from backend.app.api.router import api_router
from backend.app.core.upload_limit import UploadLimitMiddleware

app=FastAPI()
app.add_middleware(UploadLimitMiddleware)

app.include_router(api_router)
