import logging
import uuid
from time import sleep

import requests
import trafilatura
from sqlalchemy.orm import Session

from app.core.queue import enqueue_summarize_job
from app.db.session import SessionLocal
from app.models.article import Article, ArticleStatus
from app.models.job import Job, JobStatus
from app.services.job_service import create_summarize_job

CONNECT_TIMEOUT_SECONDS = 10
READ_TIMEOUT_SECONDS = 30
MAX_RETRIES = 3
MIN_EXTRACTED_TEXT_LENGTH = 200
REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (InsightFlow; +http://localhost)",
    "Accept": "text/html,application/xhtml+xml",
}
logger = logging.getLogger("rq.worker")


def _fetch_url_with_retry(url: str) -> requests.Response:
    for attempt in range(MAX_RETRIES + 1):
        logger.info("Fetching article URL: %s", url)
        try:
            response = requests.get(
                url,
                headers=REQUEST_HEADERS,
                timeout=(CONNECT_TIMEOUT_SECONDS, READ_TIMEOUT_SECONDS),
            )
        except requests.RequestException as exc:
            if attempt < MAX_RETRIES:
                backoff_seconds = 2**attempt
                logger.warning(
                    "Request exception for %s (%s). Retrying in %ss (attempt %s/%s).",
                    url,
                    exc.__class__.__name__,
                    backoff_seconds,
                    attempt + 1,
                    MAX_RETRIES + 1,
                )
                sleep(backoff_seconds)
                continue
            raise ValueError(f"Request failed after retries: {exc}") from exc

        status_code = response.status_code
        logger.info("Fetched article URL: %s (status=%s)", url, status_code)

        if status_code == 200:
            return response

        if status_code in {404, 410}:
            raise ValueError(f"HTTP {status_code} for URL: {url}")

        if status_code == 429 or 500 <= status_code <= 599:
            if attempt < MAX_RETRIES:
                backoff_seconds = 2**attempt
                logger.warning(
                    "Retryable HTTP status %s for %s. Retrying in %ss (attempt %s/%s).",
                    status_code,
                    url,
                    backoff_seconds,
                    attempt + 1,
                    MAX_RETRIES + 1,
                )
                sleep(backoff_seconds)
                continue
            raise ValueError(f"HTTP {status_code} after retries for URL: {url}")

        logger.warning("Unhandled HTTP status %s for %s", status_code, url)
        raise ValueError(f"Unhandled HTTP status {status_code} for URL: {url}")

    raise ValueError(f"Failed to fetch URL after retries: {url}")


def run_extract_job(article_id: str, job_id: str) -> None:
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

        job.status = JobStatus.RUNNING.value
        job.error = None
        db.commit()

        response = _fetch_url_with_retry(article.url)

        extracted_text = trafilatura.extract(response.text)
        if extracted_text is None or len(extracted_text.strip()) < MIN_EXTRACTED_TEXT_LENGTH:
            raise ValueError("Extracted content is missing or shorter than 200 characters")

        article.extracted_text = extracted_text
        article.status = ArticleStatus.EXTRACTED.value
        job.status = JobStatus.DONE.value
        job.error = None
        db.commit()

        summarize_job = create_summarize_job(db, article_id=article.id)
        try:
            enqueue_summarize_job(article.id, summarize_job.id)
        except Exception as exc:
            summarize_job.status = JobStatus.FAILED.value
            summarize_job.error = f"Failed to enqueue summarize job: {exc}"[:4000]
            article.status = ArticleStatus.FAILED.value
            db.commit()
            raise
    except Exception as exc:
        db.rollback()

        job = db.query(Job).filter(Job.id == parsed_job_id).first()
        article = db.query(Article).filter(Article.id == parsed_article_id).first()
        if job and job.status != JobStatus.DONE.value:
            job.status = JobStatus.FAILED.value
            job.error = str(exc)[:4000]
        if article:
            article.status = ArticleStatus.FAILED.value
        db.commit()
        raise
    finally:
        db.close()
