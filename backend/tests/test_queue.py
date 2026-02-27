import uuid
from typing import Any

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.core import queue as queue_module
from app.db.base import Base
from app.jobs.failure_callbacks import mark_job_failed_callback
from app.models.article import Article, ArticleStatus
from app.models.job import Job, JobStatus, JobType


class DummyRQJob:
    def __init__(self, job_id: str) -> None:
        self.id = job_id


class DummyQueue:
    def __init__(self) -> None:
        self.calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []

    def enqueue(self, *args: Any, **kwargs: Any) -> DummyRQJob:
        self.calls.append((args, kwargs))
        return DummyRQJob(job_id=f"rq-job-{len(self.calls)}")


def test_enqueue_pipeline_jobs_apply_stage_timeouts(monkeypatch: pytest.MonkeyPatch) -> None:
    queue = DummyQueue()
    monkeypatch.setattr(queue_module, "get_queue", lambda: queue)

    article_id = uuid.uuid4()
    extract_job_id = uuid.uuid4()
    summarize_job_id = uuid.uuid4()
    embed_job_id = uuid.uuid4()

    queue_module.enqueue_extract_job(article_id, extract_job_id)
    queue_module.enqueue_summarize_job(article_id, summarize_job_id)
    queue_module.enqueue_embed_job(article_id, embed_job_id)

    assert len(queue.calls) == 3

    extract_call = queue.calls[0]
    assert extract_call[0][0] == "app.jobs.extract_job.run_extract_job"
    assert len(extract_call[0]) == 1
    assert extract_call[1]["args"] == (str(article_id), str(extract_job_id))
    assert extract_call[1]["kwargs"] == {}
    assert extract_call[1]["job_timeout"] == queue_module.settings.EXTRACT_TIMEOUT_SECONDS
    assert extract_call[1]["on_failure"] is mark_job_failed_callback
    assert extract_call[1]["meta"]["article_id"] == str(article_id)
    assert extract_call[1]["meta"]["db_job_id"] == str(extract_job_id)

    summarize_call = queue.calls[1]
    assert summarize_call[0][0] == "app.jobs.summarize_job.run_summarize_job"
    assert len(summarize_call[0]) == 1
    assert summarize_call[1]["args"] == (str(article_id), str(summarize_job_id))
    assert summarize_call[1]["job_timeout"] == queue_module.settings.SUMMARIZE_TIMEOUT_SECONDS
    assert summarize_call[1]["on_failure"] is mark_job_failed_callback
    assert summarize_call[1]["meta"]["db_job_id"] == str(summarize_job_id)
    assert summarize_call[1]["kwargs"]["enqueue_embed"] is True

    embed_call = queue.calls[2]
    assert embed_call[0][0] == "app.jobs.embed_job.run_embed_job"
    assert len(embed_call[0]) == 1
    assert embed_call[1]["args"] == (str(article_id), str(embed_job_id))
    assert embed_call[1]["kwargs"] == {}
    assert embed_call[1]["job_timeout"] == queue_module.settings.EMBED_TIMEOUT_SECONDS
    assert embed_call[1]["on_failure"] is mark_job_failed_callback
    assert embed_call[1]["meta"]["db_job_id"] == str(embed_job_id)


def test_failure_callback_marks_job_and_article_failed(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)
    monkeypatch.setattr("app.jobs.failure_callbacks.SessionLocal", session_local)

    with session_local() as db:
        article = Article(url="https://example.com/timeout", status=ArticleStatus.SUMMARIZED.value)
        db.add(article)
        db.commit()
        db.refresh(article)

        job = Job(
            type=JobType.SUMMARIZE.value,
            status=JobStatus.RUNNING.value,
            article_id=article.id,
        )
        db.add(job)
        db.commit()
        db.refresh(job)

        class FakeRQJob:
            id = "rq-failure-1"
            args = (str(article.id), str(job.id))
            meta: dict[str, Any] = {}

        timeout_error = TimeoutError("Task exceeded maximum timeout value (1200 seconds)")
        mark_job_failed_callback(FakeRQJob(), None, TimeoutError, timeout_error, None)

        db.expire_all()
        updated_article = db.query(Article).filter(Article.id == article.id).first()
        updated_job = db.query(Job).filter(Job.id == job.id).first()

        assert updated_article is not None
        assert updated_job is not None
        assert updated_article.status == ArticleStatus.FAILED.value
        assert updated_job.status == JobStatus.FAILED.value
        assert updated_job.error is not None
        assert "timeout" in updated_job.error.lower()

    Base.metadata.drop_all(bind=engine)
