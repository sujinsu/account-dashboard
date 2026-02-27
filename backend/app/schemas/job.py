import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.models.job import JobStatus, JobType


class JobRead(BaseModel):
    id: uuid.UUID
    type: JobType
    status: JobStatus
    error: str | None
    article_id: uuid.UUID
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)
