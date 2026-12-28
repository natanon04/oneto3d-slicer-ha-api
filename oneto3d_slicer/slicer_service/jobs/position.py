from sqlalchemy import Select, func, or_, select
from sqlalchemy.orm import Session

from slicer_service.db.models import Job


def jobs_ahead_query(job: Job) -> Select[tuple[int]]:
    return select(func.count()).where(
        Job.status == "queued",
        Job.job_id != job.job_id,
        or_(
            Job.priority > job.priority,
            (Job.priority == job.priority) & (Job.created_at < job.created_at),
        ),
    )


def compute_jobs_ahead(db: Session, job: Job) -> int:
    if job.status != "queued":
        return 0
    return int(db.scalar(jobs_ahead_query(job)) or 0)


def queue_position(jobs_ahead: int) -> int:
    return jobs_ahead + 1
