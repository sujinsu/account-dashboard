import logging
import uuid

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.article import Article, ArticleStatus
from app.models.article_chunk import ArticleChunk
from app.models.job import Job, JobStatus
from app.services.llm_service import generate_embedding
from app.services.chunk_service import chunk_text

logger = logging.getLogger("rq.worker")


def run_embed_job(article_id: str, job_id: str) -> None:
    db: Session = SessionLocal()
    parsed_article_id = uuid.UUID(article_id)
    parsed_job_id = uuid.UUID(job_id)

    try:
        job = db.query(Job).filter(Job.id == parsed_job_id).first()
        article = db.query(Article).filter(Article.id == parsed_article_id).first()
        if not job:
            raise ValueError(f"Job {job_id} not found")
        if not article:
            raise ValueError(f"Article {article_id} not found")
        if not article.extracted_text:
            raise ValueError("Cannot create embedding without extracted text")

        job.status = JobStatus.RUNNING.value
        job.error = None
        db.commit()

        deleted_chunks = (
            db.query(ArticleChunk)
            .filter(ArticleChunk.article_id == article.id)
            .delete(synchronize_session=False)
        )
        if deleted_chunks > 0:
            logger.info("Deleted %s existing chunks for article %s", deleted_chunks, article.id)
        db.commit()

        chunks = chunk_text(article.extracted_text)
        if not chunks:
            raise ValueError("No chunks generated from extracted text")
        logger.info("Embedding %s chunks for article %s", len(chunks), article.id)

        for chunk_index, chunk in enumerate(chunks):
            try:
                embedding = generate_embedding(
                    model_name=settings.OLLAMA_EMBED_MODEL,
                    text=chunk,
                )
            except Exception as exc:
                raise ValueError(f"Chunk {chunk_index} embedding failed: {exc}") from exc

            if len(embedding) != settings.ARTICLE_EMBEDDING_DIMENSION:
                raise ValueError(
                    f"Chunk {chunk_index} has embedding length {len(embedding)}; expected "
                    f"{settings.ARTICLE_EMBEDDING_DIMENSION}",
                )

            db.add(
                ArticleChunk(
                    article_id=article.id,
                    chunk_index=chunk_index,
                    text=chunk,
                    embedding=embedding,
                )
            )

        article.embedding = None
        article.status = ArticleStatus.EMBEDDED.value
        job.status = JobStatus.DONE.value
        job.error = None
        db.commit()
    except Exception as exc:
        db.rollback()

        job = db.query(Job).filter(Job.id == parsed_job_id).first()
        article = db.query(Article).filter(Article.id == parsed_article_id).first()
        if job:
            job.status = JobStatus.FAILED.value
            job.error = str(exc)[:4000]
        if article:
            article.status = ArticleStatus.FAILED.value
        db.commit()
        logger.exception("Embed job failed for article %s", article_id)
        raise
    finally:
        db.close()
