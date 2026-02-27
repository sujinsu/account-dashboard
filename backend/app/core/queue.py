import uuid

from redis import Redis
from rq import Queue

from app.core.config import settings
from app.jobs.failure_callbacks import mark_job_failed_callback


def get_redis_connection() -> Redis:
    return Redis.from_url(settings.REDIS_URL)


def get_queue() -> Queue:
    return Queue("insightflow", connection=get_redis_connection())


def _enqueue_pipeline_job(
    *,
    function_path: str,
    article_id: uuid.UUID,
    job_id: uuid.UUID,
    job_timeout_seconds: int,
) -> str:
    job = get_queue().enqueue(
        function_path,
        str(article_id),
        str(job_id),
        job_timeout=job_timeout_seconds,
        on_failure=mark_job_failed_callback,
        meta={
            "article_id": str(article_id),
            "db_job_id": str(job_id),
        },
    )
    return job.id


def enqueue_extract_job(article_id: uuid.UUID, job_id: uuid.UUID) -> str:
    return _enqueue_pipeline_job(
        function_path="app.jobs.extract_job.run_extract_job",
        article_id=article_id,
        job_id=job_id,
        job_timeout_seconds=settings.EXTRACT_TIMEOUT_SECONDS,
    )


def enqueue_summarize_job(article_id: uuid.UUID, job_id: uuid.UUID) -> str:
    return _enqueue_pipeline_job(
        function_path="app.jobs.summarize_job.run_summarize_job",
        article_id=article_id,
        job_id=job_id,
        job_timeout_seconds=settings.SUMMARIZE_TIMEOUT_SECONDS,
    )


def enqueue_embed_job(article_id: uuid.UUID, job_id: uuid.UUID) -> str:
    return _enqueue_pipeline_job(
        function_path="app.jobs.embed_job.run_embed_job",
        article_id=article_id,
        job_id=job_id,
        job_timeout_seconds=settings.EMBED_TIMEOUT_SECONDS,
    )
