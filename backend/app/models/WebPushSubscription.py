from sqlalchemy.orm import Mapped,mapped_column
from sqlalchemy import DateTime, func, ForeignKey,Text,false,String
from backend.database.base import Base
from datetime import datetime

class WebPushSubscription(Base):
    __tablename__ = 'push_subscriptions'

    id:Mapped[int]=mapped_column(primary_key=True)

    auth_session_id:Mapped[int]=mapped_column(ForeignKey('auth_session.id'),index=True)

    endpoint:Mapped[str]=mapped_column(Text)

    endpoint_hash:Mapped[str]=mapped_column(String(64),unique=True)

    p256dh:Mapped[str]=mapped_column(String(255))

    auth:Mapped[str]=mapped_column(String(255))

    created_at:Mapped[datetime]=mapped_column(DateTime(timezone=True),server_default=func.now())



