import logging
import uuid

from sqlalchemy.orm import Session

from app.core.config import settings
from app.db.session import SessionLocal
from app.models.article import Article, ArticleStatus
from app.models.job import Job, JobStatus
from app.services.llm_service import generate_embedding

EMBED_HEAD_CHARS = 4000
EMBED_TAIL_CHARS = 2000
logger = logging.getLogger("rq.worker")


def _prepare_embed_text(text: str) -> str:
    max_chars = settings.OLLAMA_EMBED_MAX_CHARS
    if max_chars <= 0:
        return text
    if len(text) <= max_chars:
        return text

    head_chars = min(EMBED_HEAD_CHARS, max_chars)
    tail_budget = max_chars - head_chars
    if tail_budget <= 0:
        return text[:max_chars]

    tail_chars = min(EMBED_TAIL_CHARS, tail_budget)
    return text[:head_chars] + text[-tail_chars:]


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

        embed_text = _prepare_embed_text(article.extracted_text)
        if len(embed_text) != len(article.extracted_text):
            logger.info(
                "Embedding input truncated (original_len=%s, truncated_len=%s, max_chars=%s)",
                len(article.extracted_text),
                len(embed_text),
                settings.OLLAMA_EMBED_MAX_CHARS,
            )

        embedding = generate_embedding(
            model_name=settings.OLLAMA_EMBED_MODEL,
            text=embed_text,
        )
        if len(embedding) != settings.ARTICLE_EMBEDDING_DIMENSION:
            raise ValueError(
                f"Unexpected embedding length {len(embedding)}; expected "
                f"{settings.ARTICLE_EMBEDDING_DIMENSION}"
            )

        article.embedding = embedding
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
