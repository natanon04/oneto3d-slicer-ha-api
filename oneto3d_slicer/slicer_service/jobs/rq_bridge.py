from redis import Redis
from rq import Queue

from slicer_service.config import Settings


def make_queue(settings: Settings) -> Queue:
    redis = Redis.from_url(settings.redis_url)
    return Queue(settings.rq_queue_name, connection=redis)


def enqueue_job_id(settings: Settings, job_id: str) -> None:
    from slicer_service.workers.tasks import run_job

    make_queue(settings).enqueue(
        run_job,
        job_id,
        job_id=job_id,
        # RQ stops a job after 180 seconds unless told otherwise.
        job_timeout=settings.job_max_execution_seconds + 120,
    )
