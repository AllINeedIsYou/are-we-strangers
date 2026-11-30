from typing import Literal
from pydantic import BaseModel

MediaKind = Literal["photo", "file", "voice", "video", "circle"]


class MediaResponse(BaseModel):
    id: str
    kind: MediaKind
    name: str
    mime: str
    size: int
    duration: float | None = None
    width: int | None = None
    height: int | None = None
    url: str
