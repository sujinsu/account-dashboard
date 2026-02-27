import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.db.base import Base
from app.jobs.embed_job import _prepare_embed_text, run_embed_job
from app.models.article import Article, ArticleStatus
from app.models.job import Job, JobStatus, JobType


def test_prepare_embed_text_keeps_short_input(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.jobs.embed_job.settings.OLLAMA_EMBED_MAX_CHARS", 6000)
    text = "short text"
    assert _prepare_embed_text(text) == text


def test_prepare_embed_text_keeps_intro_and_conclusion(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("app.jobs.embed_job.settings.OLLAMA_EMBED_MAX_CHARS", 6000)
    text = ("A" * 4000) + ("B" * 3000) + ("C" * 2000)
    prepared = _prepare_embed_text(text)

    assert len(prepared) == 6000
    assert prepared.startswith("A" * 4000)
    assert prepared.endswith("C" * 2000)


def test_run_embed_job_sets_embedded_status(monkeypatch: pytest.MonkeyPatch) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    monkeypatch.setattr("app.jobs.embed_job.SessionLocal", session_local)
    monkeypatch.setattr("app.jobs.embed_job.settings.OLLAMA_EMBED_MAX_CHARS", 6000)

    captured_text: dict[str, str] = {}

    def fake_generate_embedding(model_name: str, text: str) -> list[float]:
        captured_text["value"] = text
        return [0.1] * 768

    monkeypatch.setattr("app.jobs.embed_job.generate_embedding", fake_generate_embedding)

    with session_local() as db:
        article = Article(
            url=f"https://example.com/{uuid.uuid4()}",
            extracted_text=("A" * 4000) + ("B" * 5000) + ("C" * 2000),
            status=ArticleStatus.SUMMARIZED.value,
        )
        db.add(article)
        db.commit()
        db.refresh(article)

        job = Job(
            type=JobType.EMBED.value,
            status=JobStatus.QUEUED.value,
            article_id=article.id,
        )
        db.add(job)
        db.commit()
        db.refresh(job)

        run_embed_job(str(article.id), str(job.id))

        db.expire_all()
        updated_article = db.query(Article).filter(Article.id == article.id).first()
        updated_job = db.query(Job).filter(Job.id == job.id).first()

        assert updated_article is not None
        assert updated_job is not None
        assert updated_article.status == ArticleStatus.EMBEDDED.value
        assert isinstance(updated_article.embedding, list)
        assert len(updated_article.embedding) == 768
        assert updated_job.status == JobStatus.DONE.value
        assert updated_job.error is None

    truncated = captured_text.get("value")
    assert truncated is not None
    assert len(truncated) == 6000
    assert truncated.startswith("A" * 4000)
    assert truncated.endswith("C" * 2000)

    Base.metadata.drop_all(bind=engine)
