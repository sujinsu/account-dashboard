import uuid
import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.queue import enqueue_extract_job, enqueue_summarize_job
from app.db.session import get_db
from app.models.article import ArticleStatus
from app.models.job import JobStatus
from app.schemas.article import (
    ArticleChunkRead,
    ArticleCreate,
    ArticleDetailRead,
    ArticleListItem,
    ArticleStatusUpdate,
    ArticleUpsertResponse,
)
from app.schemas.job import JobRead
from app.services.article_service import (
    build_chunk_snippet,
    create_article,
    delete_article,
    get_article,
    get_article_by_url,
    get_article_last_failed_error,
    get_article_tldr,
    list_article_chunks,
    list_articles,
    update_article_status,
)
from app.services.job_service import create_extract_job, create_summarize_job, list_article_jobs

router = APIRouter(prefix="/articles", tags=["articles"])
DBSession = Annotated[Session, Depends(get_db)]
logger = logging.getLogger(__name__)


@router.post("", response_model=ArticleUpsertResponse, status_code=status.HTTP_201_CREATED)
def create_article_endpoint(
    article_in: ArticleCreate,
    response: Response,
    db: DBSession,
) -> ArticleUpsertResponse:
    existing = get_article_by_url(db, article_in.url)
    if existing:
        response.status_code = status.HTTP_200_OK
        return ArticleUpsertResponse(
            id=existing.id,
            url=existing.url,
            status=existing.status,
            updated_at=existing.updated_at,
            tldr=get_article_tldr(existing),
            existing=True,
        )

    try:
        article = create_article(db, url=article_in.url)
    except IntegrityError:
        db.rollback()
        existing = get_article_by_url(db, article_in.url)
        if existing is None:
            raise HTTPException(
                status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
                detail="Unable to create article",
            )
        response.status_code = status.HTTP_200_OK
        return ArticleUpsertResponse(
            id=existing.id,
            url=existing.url,
            status=existing.status,
            updated_at=existing.updated_at,
            tldr=get_article_tldr(existing),
            existing=True,
        )

    job = create_extract_job(db, article_id=article.id)
    try:
        enqueue_extract_job(article.id, job.id)
    except Exception as exc:
        logger.exception(
            "Failed to enqueue extract job: article_id=%s db_job_id=%s redis_host=%s redis_port=%s",
            article.id,
            job.id,
            settings.REDIS_HOST,
            settings.REDIS_PORT,
        )
        job.status = JobStatus.FAILED.value
        job.error = f"Failed to enqueue extract job: {exc}"
        article.status = ArticleStatus.FAILED.value
        db.commit()
        db.refresh(article)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": "Article created but extraction job enqueue failed",
                "hint": "Verify Redis connectivity from backend to redis:6379 and worker queue settings.",
                "error": str(exc)[:500],
            },
        ) from exc

    db.refresh(article)
    return ArticleUpsertResponse(
        id=article.id,
        url=article.url,
        status=article.status,
        updated_at=article.updated_at,
        tldr=get_article_tldr(article),
        existing=False,
    )


@router.get("", response_model=list[ArticleListItem])
def list_articles_endpoint(
    db: DBSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    status: ArticleStatus | None = Query(default=None),
) -> list[ArticleListItem]:
    articles = list_articles(db, limit=limit, offset=offset, status=status)
    return [
        ArticleListItem(
            id=article.id,
            url=article.url,
            status=article.status,
            updated_at=article.updated_at,
            tldr=get_article_tldr(article),
        )
        for article in articles
    ]


@router.get("/{article_id}", response_model=ArticleDetailRead)
def get_article_endpoint(article_id: uuid.UUID, db: DBSession) -> ArticleDetailRead:
    article = get_article(db, article_id)
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found")
    return ArticleDetailRead(
        id=article.id,
        url=article.url,
        status=article.status,
        summary_json=article.summary_json,
        created_at=article.created_at,
        updated_at=article.updated_at,
        tldr=get_article_tldr(article),
        last_error=get_article_last_failed_error(db, article.id),
    )


@router.get("/{article_id}/jobs", response_model=list[JobRead])
def list_article_jobs_endpoint(article_id: uuid.UUID, db: DBSession) -> list[JobRead]:
    article = get_article(db, article_id)
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found")
    return list_article_jobs(db, article_id=article.id)


@router.get("/{article_id}/chunks", response_model=list[ArticleChunkRead])
def list_article_chunks_endpoint(article_id: uuid.UUID, db: DBSession) -> list[ArticleChunkRead]:
    article = get_article(db, article_id)
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found")

    chunks = list_article_chunks(db, article_id=article.id)
    return [
        ArticleChunkRead(
            chunk_index=chunk.chunk_index,
            snippet=build_chunk_snippet(chunk.text),
        )
        for chunk in chunks
    ]


@router.patch("/{article_id}", response_model=ArticleDetailRead)
def patch_article_endpoint(
    article_id: uuid.UUID,
    article_in: ArticleStatusUpdate,
    db: DBSession,
) -> ArticleDetailRead:
    article = get_article(db, article_id)
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found")
    updated = update_article_status(db, article=article, status=article_in.status)
    return ArticleDetailRead(
        id=updated.id,
        url=updated.url,
        status=updated.status,
        summary_json=updated.summary_json,
        created_at=updated.created_at,
        updated_at=updated.updated_at,
        tldr=get_article_tldr(updated),
        last_error=get_article_last_failed_error(db, updated.id),
    )


@router.delete("/{article_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_article_endpoint(article_id: uuid.UUID, db: DBSession) -> Response:
    article = get_article(db, article_id)
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found")
    delete_article(db, article)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{article_id}/resummarize", response_model=ArticleDetailRead, status_code=202)
def resummarize_article_endpoint(article_id: uuid.UUID, db: DBSession) -> ArticleDetailRead:
    article = get_article(db, article_id)
    if not article:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Article not found")
    if not article.extracted_text:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Cannot summarize article without extracted text",
        )

    final_status = (
        ArticleStatus.EMBEDDED.value
        if article.status == ArticleStatus.EMBEDDED.value
        else ArticleStatus.SUMMARIZED.value
    )

    job = create_summarize_job(db, article_id=article.id)
    try:
        enqueue_summarize_job(
            article.id,
            job.id,
            enqueue_embed=False,
            final_status=final_status,
        )
    except Exception as exc:
        logger.exception(
            "Failed to enqueue resummarize job: article_id=%s db_job_id=%s redis_host=%s redis_port=%s",
            article.id,
            job.id,
            settings.REDIS_HOST,
            settings.REDIS_PORT,
        )
        job.status = JobStatus.FAILED.value
        job.error = f"Failed to enqueue summarize job: {exc}"[:4000]
        article.status = ArticleStatus.FAILED.value
        db.commit()
        db.refresh(article)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "message": "Resummarize enqueue failed",
                "hint": "Verify Redis connectivity from backend to redis:6379 and worker queue settings.",
                "error": str(exc)[:500],
            },
        ) from exc

    article.status = ArticleStatus.EXTRACTED.value
    db.commit()
    db.refresh(article)

    return ArticleDetailRead(
        id=article.id,
        url=article.url,
        status=article.status,
        summary_json=article.summary_json,
        created_at=article.created_at,
        updated_at=article.updated_at,
        tldr=get_article_tldr(article),
        last_error=get_article_last_failed_error(db, article.id),
    )
