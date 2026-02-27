import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.article import ArticleStatus


class ArticleCreate(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class ArticleStatusUpdate(BaseModel):
    status: ArticleStatus


class ArticleRead(BaseModel):
    id: uuid.UUID
    url: str
    title: str | None
    extracted_text: str | None
    status: ArticleStatus
    summary_json: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
