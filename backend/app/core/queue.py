import uuid

from redis import Redis
from rq import Queue

from app.core.config import settings


def get_redis_connection() -> Redis:
    return Redis.from_url(settings.REDIS_URL)


def get_queue() -> Queue:
    return Queue("insightflow", connection=get_redis_connection())


def enqueue_extract_job(article_id: uuid.UUID, job_id: uuid.UUID) -> str:
    job = get_queue().enqueue(
        "app.jobs.extract_job.run_extract_job",
        str(article_id),
        str(job_id),
    )
    return job.id


def enqueue_summarize_job(article_id: uuid.UUID, job_id: uuid.UUID) -> str:
    job = get_queue().enqueue(
        "app.jobs.summarize_job.run_summarize_job",
        str(article_id),
        str(job_id),
    )
    return job.id


def enqueue_embed_job(article_id: uuid.UUID, job_id: uuid.UUID) -> str:
    job = get_queue().enqueue(
        "app.jobs.embed_job.run_embed_job",
        str(article_id),
        str(job_id),
    )
    return job.id
