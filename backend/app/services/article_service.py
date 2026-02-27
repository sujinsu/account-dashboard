import uuid
from typing import Any

from sqlalchemy import desc
from sqlalchemy.orm import Session

from app.models.article import Article, ArticleStatus
from app.models.article_chunk import ArticleChunk
from app.models.job import Job, JobStatus


def get_article_by_url(db: Session, url: str) -> Article | None:
    return db.query(Article).filter(Article.url == url).first()


def create_article(db: Session, url: str) -> Article:
    article = Article(url=url, status=ArticleStatus.NEW.value)
    db.add(article)
    db.commit()
    db.refresh(article)
    return article


def delete_article(db: Session, article: Article) -> None:
    db.delete(article)
    db.commit()


def list_articles(
    db: Session,
    *,
    limit: int = 20,
    offset: int = 0,
    status: ArticleStatus | None = None,
) -> list[Article]:
    query = db.query(Article)
    if status is not None:
        query = query.filter(Article.status == status.value)
    return query.order_by(desc(Article.created_at)).offset(offset).limit(limit).all()


def get_article(db: Session, article_id: uuid.UUID) -> Article | None:
    return db.query(Article).filter(Article.id == article_id).first()


def list_article_chunks(db: Session, article_id: uuid.UUID) -> list[ArticleChunk]:
    return (
        db.query(ArticleChunk)
        .filter(ArticleChunk.article_id == article_id)
        .order_by(ArticleChunk.chunk_index.asc())
        .all()
    )


def update_article_status(db: Session, article: Article, status: ArticleStatus) -> Article:
    article.status = status.value
    db.commit()
    db.refresh(article)
    return article


def get_article_tldr(article: Article) -> str | None:
    summary_json = article.summary_json
    if not isinstance(summary_json, dict):
        return None
    tldr = summary_json.get("tldr")
    return tldr if isinstance(tldr, str) else None


def get_article_last_failed_error(db: Session, article_id: uuid.UUID) -> str | None:
    failed_job = (
        db.query(Job)
        .filter(
            Job.article_id == article_id,
            Job.status == JobStatus.FAILED.value,
            Job.error.isnot(None),
        )
        .order_by(desc(Job.created_at))
        .first()
    )
    if failed_job is None:
        return None
    return failed_job.error


def keyword_score_from_text(query: str, title: str | None, extracted_text: str | None) -> float:
    normalized_query = query.strip().lower()
    if not normalized_query:
        return 0.0

    score = 0.0
    if title and normalized_query in title.lower():
        score += 2.0
    if extracted_text and normalized_query in extracted_text.lower():
        score += 1.0
    return score


def extract_tldr(summary_json: dict[str, Any] | None) -> str | None:
    if not isinstance(summary_json, dict):
        return None
    tldr = summary_json.get("tldr")
    return tldr if isinstance(tldr, str) else None


def build_chunk_snippet(text: str, max_chars: int = 200) -> str:
    compact = " ".join(text.split())
    if len(compact) <= max_chars:
        return compact
    return f"{compact[:max_chars].rstrip()}..."
