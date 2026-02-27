import uuid

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app import models  # noqa: F401
from app.db.base import Base
from app.jobs.embed_job import run_embed_job
from app.models.article import Article, ArticleStatus
from app.models.article_chunk import ArticleChunk
from app.models.job import Job, JobStatus, JobType
from app.services.chunk_service import chunk_text


def test_chunk_text_builds_overlapping_chunks() -> None:
    text = "\n\n".join(
        [
            "Paragraph one " * 260,
            "Paragraph two " * 260,
            "Paragraph three " * 260,
        ]
    )
    chunks = chunk_text(text)
    assert len(chunks) >= 2
    overlap_seed = chunks[0][-300:].strip()
    assert overlap_seed[:120] in chunks[1]


def test_run_embed_job_creates_chunks_and_marks_embedded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    session_local = sessionmaker(autocommit=False, autoflush=False, bind=engine)
    Base.metadata.create_all(bind=engine)

    monkeypatch.setattr("app.jobs.embed_job.SessionLocal", session_local)

    captured_chunk_texts: list[str] = []

    def fake_generate_embedding(model_name: str, text: str) -> list[float]:
        captured_chunk_texts.append(text)
        return [0.1] * 768

    monkeypatch.setattr("app.jobs.embed_job.generate_embedding", fake_generate_embedding)

    extracted_text = "\n\n".join(
        [
            "A" * 1800,
            "B" * 1800,
            "C" * 1800,
            "D" * 1800,
            "E" * 1800,
            "F" * 1800,
        ]
    )

    with session_local() as db:
        article = Article(
            url=f"https://example.com/{uuid.uuid4()}",
            extracted_text=extracted_text,
            status=ArticleStatus.SUMMARIZED.value,
        )
        db.add(article)
        db.commit()
        db.refresh(article)

        stale_chunk = ArticleChunk(
            article_id=article.id,
            chunk_index=0,
            text="stale chunk",
            embedding=[0.5] * 768,
        )
        db.add(stale_chunk)
        db.commit()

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
        chunks = (
            db.query(ArticleChunk)
            .filter(ArticleChunk.article_id == article.id)
            .order_by(ArticleChunk.chunk_index.asc())
            .all()
        )

        assert updated_article is not None
        assert updated_job is not None
        assert updated_article.status == ArticleStatus.EMBEDDED.value
        assert updated_job.status == JobStatus.DONE.value
        assert updated_job.error is None
        assert len(chunks) >= 2
        assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))
        assert all(len(chunk.embedding) == 768 for chunk in chunks)
        assert all(chunk.text != "stale chunk" for chunk in chunks)

    assert len(captured_chunk_texts) >= 2
    Base.metadata.drop_all(bind=engine)
