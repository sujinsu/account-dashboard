import json
import logging
import uuid
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.queue import enqueue_embed_job
from app.db.session import SessionLocal
from app.models.article import Article, ArticleStatus
from app.models.job import Job, JobStatus
from app.services.job_service import create_embed_job
from app.services.llm_service import generate_text

SUMMARY_MAX_ATTEMPTS = 2
SUMMARY_SOURCE_MAX_CHARS = 12000
SUMMARY_REQUEST_TIMEOUT_SECONDS = max(30, settings.SUMMARIZE_TIMEOUT_SECONDS - 30)
logger = logging.getLogger("rq.worker")


def _build_summary_prompt(text: str, retry: bool) -> str:
    strict_instruction = (
        "Previous output was invalid. Return exactly one JSON object and no extra text."
        if retry
        else "Return exactly one JSON object and no extra text."
    )
    language_instruction = (
        f'Target output language is "{settings.SUMMARY_LANG}". '
        '"tldr", "key_points", and "takeaways" must be in Korean. '
        '"glossary.definition" must be in Korean. '
        '"glossary.term" must keep the original English technical term from the source and must '
        "not be translated."
    )
    return (
        "Summarize the article content below in a concise, study-friendly style.\n"
        f"{strict_instruction}\n"
        f"{language_instruction}\n"
        "Return strict JSON with this exact schema and keys only:\n"
        '{"tldr":string,"key_points":[string],"takeaways":[string],'
        '"glossary":[{"term":string,"definition":string}]}\n'
        "Keep arrays concise.\n"
        "Article content:\n"
        f"{text[:SUMMARY_SOURCE_MAX_CHARS]}"
    )


def _validate_summary_payload(payload: Any) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise ValueError("Summary payload is not a JSON object")

    required_keys = {"tldr", "key_points", "takeaways", "glossary"}
    payload_keys = set(payload.keys())
    if payload_keys != required_keys:
        raise ValueError(
            "Summary payload keys must be exactly: tldr, key_points, takeaways, glossary",
        )

    tldr = payload.get("tldr")
    key_points = payload.get("key_points")
    takeaways = payload.get("takeaways")
    glossary = payload.get("glossary")

    if not isinstance(tldr, str) or not tldr.strip():
        raise ValueError("Summary payload.tldr must be a non-empty string")
    if not isinstance(key_points, list) or not all(
        isinstance(item, str) and item.strip() for item in key_points
    ):
        raise ValueError("Summary payload.key_points must be a list of strings")
    if not isinstance(takeaways, list) or not all(
        isinstance(item, str) and item.strip() for item in takeaways
    ):
        raise ValueError("Summary payload.takeaways must be a list of strings")
    if not isinstance(glossary, list):
        raise ValueError("Summary payload.glossary must be a list")

    for item in glossary:
        if not isinstance(item, dict):
            raise ValueError("Summary payload.glossary items must be objects")
        if set(item.keys()) != {"term", "definition"}:
            raise ValueError("Summary glossary item keys must be exactly: term, definition")
        term = item.get("term")
        definition = item.get("definition")
        if (
            not isinstance(term, str)
            or not term.strip()
            or not isinstance(definition, str)
            or not definition.strip()
        ):
            raise ValueError("Summary glossary item must contain non-empty term and definition")

    return payload


def _generate_valid_summary_payload(text: str) -> dict[str, Any]:
    last_error: Exception | None = None
    for attempt in range(SUMMARY_MAX_ATTEMPTS):
        prompt = _build_summary_prompt(text=text, retry=attempt > 0)
        try:
            raw_output = generate_text(
                model_name=settings.OLLAMA_SUMMARY_MODEL,
                prompt=prompt,
                timeout_seconds=SUMMARY_REQUEST_TIMEOUT_SECONDS,
            )
            parsed = json.loads(raw_output)
            return _validate_summary_payload(parsed)
        except (ValueError, json.JSONDecodeError) as exc:
            last_error = exc

    if last_error is None:
        raise ValueError("Unable to generate summary payload")
    raise ValueError(f"Unable to generate valid summary JSON: {last_error}") from last_error


def run_summarize_job(
    article_id: str,
    job_id: str,
    enqueue_embed: bool = True,
    final_status: str | None = None,
) -> None:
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
            raise ValueError("Cannot summarize article without extracted text")

        job.status = JobStatus.RUNNING.value
        job.error = None
        db.commit()

        summary_payload = _generate_valid_summary_payload(article.extracted_text)

        article.summary_json = summary_payload
        article.status = ArticleStatus.SUMMARIZED.value
        job.status = JobStatus.DONE.value
        job.error = None
        db.commit()

        if enqueue_embed:
            embed_job = create_embed_job(db, article_id=article.id)
            try:
                enqueue_embed_job(article.id, embed_job.id)
            except Exception as exc:
                embed_job.status = JobStatus.FAILED.value
                embed_job.error = f"Failed to enqueue embed job: {exc}"[:4000]
                article.status = ArticleStatus.FAILED.value
                db.commit()
                raise
        else:
            target_status = final_status or ArticleStatus.SUMMARIZED.value
            if target_status not in {ArticleStatus.SUMMARIZED.value, ArticleStatus.EMBEDDED.value}:
                target_status = ArticleStatus.SUMMARIZED.value
            article.status = target_status
            db.commit()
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
        logger.exception("Summarize job failed for article %s", article_id)
        raise
    finally:
        db.close()
