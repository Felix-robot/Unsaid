"""One cached description per uploaded image (app.vision.service)."""

import uuid
from datetime import datetime

from sqlmodel import Field, SQLModel

from app.agent.models import utc_now


class MediaCaption(SQLModel, table=True):
    """What an image shows, written once by the vision model and reused by group summaries and @Tiro.
    No foreign key: removing media never has to wait on this; account deletion clears it."""

    __tablename__ = "media_caption"

    media_id: uuid.UUID = Field(primary_key=True)
    text: str = Field(default="", max_length=200)
    tokens: int = 0
    created_at: datetime = Field(default_factory=utc_now)
