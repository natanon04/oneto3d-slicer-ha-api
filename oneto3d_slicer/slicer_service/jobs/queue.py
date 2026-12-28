from __future__ import annotations

from datetime import UTC, datetime
from typing import Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from slicer_service.config import Settings
from slicer_service.db.models import Job


EnqueueFn = Callable[[str], None]


def next_queued_job(db: Session) -> Job | None:
    return db.scalar(
        select(Job)
        .where(Job.status == "queued")
        .order_by(Job.priority.desc(), Job.created_at.asc())
        .limit(1)
    )


def processing_count(db: Session) -> int:
    from sqlalchemy import func

    return int(db.scalar(select(func.count()).where(Job.status == "processing")) or 0)


def try_dispatch(db: Session, settings: Settings, enqueue: EnqueueFn) -> str | None:
    if processing_count(db) >= 1:
        return None
    job = next_queued_job(db)
    if job is None:
        return None
    now = datetime.now(UTC)
    if job.rq_enqueued_at is not None:
        age = (now - job.rq_enqueued_at.replace(tzinfo=job.rq_enqueued_at.tzinfo or UTC)).total_seconds()
        if age < 30:
            return None
    try:
        enqueue(job.job_id)
    except Exception:
        db.commit()
        return None
    job.rq_enqueued_at = now
    db.commit()
    return job.job_id


def recover_stale_jobs(db: Session, settings: Settings) -> list[str]:
    now = datetime.now(UTC)
    changed: list[str] = []
    processing = db.scalars(select(Job).where(Job.status == "processing")).all()
    for job in processing:
        if job.heartbeat_at is None:
            continue
        hb = job.heartbeat_at
        if hb.tzinfo is None:
            hb = hb.replace(tzinfo=UTC)
        if (now - hb).total_seconds() < settings.job_stale_seconds:
            continue
        if job.retry_count < settings.job_max_retries:
            job.retry_count += 1
            job.status = "queued"
            job.queued_at = now
            job.worker_id = None
            job.rq_enqueued_at = None
            job.started_at = None
        else:
            job.status = "failed"
            job.failed_at = now
            job.error_code = "WORKER_ERROR"
            job.error_message = "worker heartbeat stale"
        changed.append(job.job_id)
    if changed:
        db.commit()
    return changed
