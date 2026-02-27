import uuid

from sqlalchemy.orm import Session

from app.models.job import Job, JobStatus, JobType


def create_job(db: Session, article_id: uuid.UUID, job_type: JobType) -> Job:
    job = Job(
        type=job_type.value,
        status=JobStatus.QUEUED.value,
        article_id=article_id,
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def create_extract_job(db: Session, article_id: uuid.UUID) -> Job:
    return create_job(db, article_id=article_id, job_type=JobType.EXTRACT)


def create_summarize_job(db: Session, article_id: uuid.UUID) -> Job:
    return create_job(db, article_id=article_id, job_type=JobType.SUMMARIZE)


def create_embed_job(db: Session, article_id: uuid.UUID) -> Job:
    return create_job(db, article_id=article_id, job_type=JobType.EMBED)


def list_article_jobs(db: Session, article_id: uuid.UUID) -> list[Job]:
    return (
        db.query(Job)
        .filter(Job.article_id == article_id)
        .order_by(Job.created_at.asc(), Job.id.asc())
        .all()
    )
