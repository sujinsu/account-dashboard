import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.queue import enqueue_extract_job
from app.db.session import get_db
from app.models.article import ArticleStatus
from app.models.job import JobStatus
from app.schemas.article import ArticleCreate, ArticleRead, ArticleStatusUpdate
from app.schemas.job import JobRead
from app.services.article_service import (
    create_article,
    get_article,
    get_article_by_url,
    list_articles,
    update_article_status,
)
from app.services.job_service import create_extract_job, list_article_jobs

router = APIRouter(prefix="/articles", tags=["articles"])
DBSession = Annotated[Session, Depends(get_db)]


@router.post("", response_model=ArticleRead, status_code=status.HTTP_201_CREATED)
def create_article_endpoint(article_in: ArticleCreate, db: DBSession) -> ArticleRead:
    existing = get_article_by_url(db, article_in.url)
    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Article URL already exists",
        )

    try:
        article = create_article(db, url=article_in.url)
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Article URL already exists",
        ) from exc

    job = create_extract_job(db, article_id=article.id)
    try:
        enqueue_extract_job(article.id, job.id)
    except Exception as exc:
        job.status = JobStatus.FAILED.value
        job.error = f"Failed to enqueue extract job: {exc}"
        article.status = ArticleStatus.FAILED.value
        db.commit()
        db.refresh(article)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Article created but extraction job enqueue failed",
        ) from exc

    db.refresh(article)
    return article


@router.get("", response_model=list[ArticleRead])
def list_articles_endpoint(db: DBSession) -> list[ArticleRead]:
    return list_articles(db)


@router.get("/{article_id}", response_model=ArticleRead)
def get_article_endpoint(article_id: uuid.UUID, db: DBSession) -> ArticleRead:
    article = get_article(db, article_id)
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found")
    return article


@router.get("/{article_id}/jobs", response_model=list[JobRead])
def list_article_jobs_endpoint(article_id: uuid.UUID, db: DBSession) -> list[JobRead]:
    article = get_article(db, article_id)
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found")
    return list_article_jobs(db, article_id=article.id)


@router.patch("/{article_id}", response_model=ArticleRead)
def patch_article_endpoint(
    article_id: uuid.UUID,
    article_in: ArticleStatusUpdate,
    db: DBSession,
) -> ArticleRead:
    article = get_article(db, article_id)
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found")
    return update_article_status(db, article=article, status=article_in.status)
