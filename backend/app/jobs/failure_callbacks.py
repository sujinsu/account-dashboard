import logging
import uuid
from typing import Any

from redis import Redis
from rq.job import Job as RQJob

from app.db.session import SessionLocal
from app.models.article import Article, ArticleStatus
from app.models.job import Job, JobStatus

logger = logging.getLogger("rq.worker")


def _parse_uuid(value: Any) -> uuid.UUID | None:
    if isinstance(value, uuid.UUID):
        return value
    if not isinstance(value, str):
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def _extract_ids(job: RQJob) -> tuple[uuid.UUID | None, uuid.UUID | None]:
    article_id = _parse_uuid(job.meta.get("article_id"))
    db_job_id = _parse_uuid(job.meta.get("db_job_id"))

    if article_id is None and len(job.args) >= 1:
        article_id = _parse_uuid(job.args[0])
    if db_job_id is None and len(job.args) >= 2:
        db_job_id = _parse_uuid(job.args[1])

    return article_id, db_job_id


def mark_job_failed_callback(
    rq_job: RQJob,
    _connection: Redis,
    exc_type: type[BaseException] | None,
    exc_value: BaseException | None,
    _traceback: Any,
) -> None:
    article_id, db_job_id = _extract_ids(rq_job)
    if db_job_id is None:
        logger.warning("Unable to map failed RQ job %s to DB job", rq_job.id)
        return

    exception_name = exc_type.__name__ if exc_type else "JobFailure"
    detail = str(exc_value).strip() if exc_value else "Job failed without exception detail"
    if detail.startswith(exception_name):
        error_text = detail
    else:
        error_text = f"{exception_name}: {detail}"

    db = SessionLocal()
    try:
        db_job = db.query(Job).filter(Job.id == db_job_id).first()
        if db_job and db_job.status != JobStatus.DONE.value:
            db_job.status = JobStatus.FAILED.value
            db_job.error = error_text[:4000]

            if article_id is None:
                article_id = db_job.article_id

        article = db.query(Article).filter(Article.id == article_id).first() if article_id else None
        if article:
            article.status = ArticleStatus.FAILED.value

        db.commit()
    except Exception:
        db.rollback()
        logger.exception("Failed to persist RQ job failure for rq_job_id=%s", rq_job.id)
    finally:
        db.close()
