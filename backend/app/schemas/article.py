import uuid
from datetime import datetime
from enum import Enum
from typing import Any

from pydantic import BaseModel, ConfigDict, Field

from app.models.article import ArticleStatus


class ArticleCreate(BaseModel):
    url: str = Field(min_length=1, max_length=2048)


class ArticleStatusUpdate(BaseModel):
    status: ArticleStatus


class ArticleListItem(BaseModel):
    id: uuid.UUID
    url: str
    status: ArticleStatus
    updated_at: datetime
    tldr: str | None


class ArticleDetailRead(BaseModel):
    id: uuid.UUID
    url: str
    status: ArticleStatus
    summary_json: dict[str, Any] | None
    created_at: datetime
    updated_at: datetime
    tldr: str | None
    last_error: str | None


class ArticleUpsertResponse(BaseModel):
    id: uuid.UUID
    url: str
    status: ArticleStatus
    updated_at: datetime
    tldr: str | None
    existing: bool


class SearchMode(str, Enum):
    KEYWORD = "keyword"
    SEMANTIC = "semantic"
    HYBRID = "hybrid"


class SearchResultItem(BaseModel):
    id: uuid.UUID
    url: str
    status: ArticleStatus
    tldr: str | None
    score: float
    chunk_preview: str | None = None
    distance: float | None = None


class ArticleChunkRead(BaseModel):
    chunk_index: int
    snippet: str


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
