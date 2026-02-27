import uuid
import logging

from redis import Redis
from rq import Queue

from app.core.config import settings
from app.jobs.failure_callbacks import mark_job_failed_callback

logger = logging.getLogger(__name__)


def get_redis_connection() -> Redis:
    return Redis.from_url(
        settings.redis_connection_url,
        socket_connect_timeout=5,
        socket_timeout=5,
        health_check_interval=30,
    )


def get_queue() -> Queue:
    return Queue("insightflow", connection=get_redis_connection())


def _enqueue_pipeline_job(
    *,
    function_path: str,
    article_id: uuid.UUID,
    job_id: uuid.UUID,
    job_timeout_seconds: int,
    function_kwargs: dict[str, object] | None = None,
) -> str:
    try:
        job = get_queue().enqueue(
            function_path,
            args=(str(article_id), str(job_id)),
            kwargs=function_kwargs or {},
            job_timeout=job_timeout_seconds,
            on_failure=mark_job_failed_callback,
            meta={
                "article_id": str(article_id),
                "db_job_id": str(job_id),
            },
        )
    except Exception as exc:
        logger.exception(
            "Queue enqueue failed: function=%s article_id=%s db_job_id=%s redis_target=%s:%s/%s",
            function_path,
            article_id,
            job_id,
            settings.REDIS_HOST,
            settings.REDIS_PORT,
            settings.REDIS_DB,
        )
        raise RuntimeError(
            f"Failed to enqueue job to Redis at {settings.REDIS_HOST}:{settings.REDIS_PORT}: {exc}",
        ) from exc

    return job.id


def enqueue_extract_job(article_id: uuid.UUID, job_id: uuid.UUID) -> str:
    return _enqueue_pipeline_job(
        function_path="app.jobs.extract_job.run_extract_job",
        article_id=article_id,
        job_id=job_id,
        job_timeout_seconds=settings.EXTRACT_TIMEOUT_SECONDS,
    )


def enqueue_summarize_job(
    article_id: uuid.UUID,
    job_id: uuid.UUID,
    *,
    enqueue_embed: bool = True,
    final_status: str | None = None,
) -> str:
    function_kwargs: dict[str, object] = {"enqueue_embed": enqueue_embed}
    if final_status is not None:
        function_kwargs["final_status"] = final_status

    return _enqueue_pipeline_job(
        function_path="app.jobs.summarize_job.run_summarize_job",
        article_id=article_id,
        job_id=job_id,
        job_timeout_seconds=settings.SUMMARIZE_TIMEOUT_SECONDS,
        function_kwargs=function_kwargs,
    )


def enqueue_embed_job(article_id: uuid.UUID, job_id: uuid.UUID) -> str:
    return _enqueue_pipeline_job(
        function_path="app.jobs.embed_job.run_embed_job",
        article_id=article_id,
        job_id=job_id,
        job_timeout_seconds=settings.EMBED_TIMEOUT_SECONDS,
    )
