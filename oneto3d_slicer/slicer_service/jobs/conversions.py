"""STEP -> STL conversions. They live in Redis and storage only: a conversion is
finished or abandoned within minutes, so it needs no database row."""

from __future__ import annotations

import logging
import re
import time
from datetime import UTC, datetime

from redis import Redis
from rq import Queue
from rq.exceptions import NoSuchJobError
from rq.job import Job as RqJob

from slicer_service.api.errors import ApiError
from slicer_service.config import Settings
from slicer_service.db.models import ApiKey
from slicer_service.jobs.download import filename_from_url, validate_remote_url
from slicer_service.storage.base import Storage

logger = logging.getLogger(__name__)

STEP_SUFFIX = {".step", ".stp"}
_ID_PATTERN = r"[A-Za-z0-9_-]{1,64}"
_FILES_KEY = "conversions:files"
# Download, start-up and storage time on top of the conversion itself.
_OVERHEAD_SECONDS = 60


def redis_connection(settings: Settings) -> Redis:
    return Redis.from_url(settings.redis_url)


def result_key(conversion_id: str) -> str:
    return f"conversions/{conversion_id}/result.stl"


def _rq_id(conversion_id: str) -> str:
    return f"convert-{conversion_id}"


def _job_timeout(settings: Settings) -> int:
    return settings.convert_max_execution_seconds + _OVERHEAD_SECONDS


def _fetch(conversion_id: str, redis: Redis) -> RqJob | None:
    try:
        return RqJob.fetch(_rq_id(conversion_id), connection=redis)
    except NoSuchJobError:
        return None


def create_conversion(settings: Settings, key: ApiKey, conversion_id: str, file_url: str) -> dict:
    if not re.fullmatch(_ID_PATTERN, conversion_id):
        raise ApiError(400, "INVALID_PARAMETER", "conversionId must be alphanumeric")
    validate_remote_url(file_url, settings, kind="fileUrl")
    filename_from_url(file_url, STEP_SUFFIX)
    redis = redis_connection(settings)
    if _fetch(conversion_id, redis) is None:
        Queue(settings.convert_queue_name, connection=redis).enqueue(
            "slicer_service.workers.conversions.run_conversion",
            conversion_id,
            file_url,
            job_id=_rq_id(conversion_id),
            # RQ logs this; the default would put the signed file URL in the log.
            description=f"conversion {conversion_id}",
            job_timeout=_job_timeout(settings),
            ttl=settings.convert_max_wait_seconds,
            result_ttl=settings.convert_result_ttl_seconds,
            failure_ttl=settings.convert_result_ttl_seconds,
            meta={"key_id": key.key_id},
        )
    return get_conversion(settings, key, conversion_id)


def get_conversion(settings: Settings, key: ApiKey, conversion_id: str) -> dict:
    job = _fetch(conversion_id, redis_connection(settings))
    if job is None or (key.client_type != "internal" and job.meta.get("key_id") != key.key_id):
        raise ApiError(404, "NOT_FOUND", "conversion not found")
    body: dict = {"conversion_id": conversion_id}
    status = job.get_status()
    if status == "finished":
        error = job.return_value()
        if error is None:
            return {**body, "status": "completed"}
        return {**body, "status": "failed", "error": {"code": error}}
    if status == "started":
        started = job.started_at
        if started is not None and started.tzinfo is None:
            started = started.replace(tzinfo=UTC)
        # The worker was killed or restarted before it could report back.
        lost = started is not None and (datetime.now(UTC) - started).total_seconds() > _job_timeout(settings) + 30
        if not lost:
            return {**body, "status": "processing"}
    elif status in {"queued", "deferred", "scheduled"}:
        return {**body, "status": "queued", "jobs_ahead": job.get_position() or 0}
    return {**body, "status": "failed", "error": {"code": "WORKER_ERROR"}}


def remember_result(settings: Settings, conversion_id: str) -> None:
    expires = time.time() + settings.convert_result_ttl_seconds
    redis_connection(settings).zadd(_FILES_KEY, {result_key(conversion_id): expires})


def purge_expired_results(settings: Settings, storage: Storage, *, now: float | None = None) -> list[str]:
    redis = redis_connection(settings)
    removed = []
    for raw in redis.zrangebyscore(_FILES_KEY, 0, now or time.time()):
        storage_key = raw.decode()
        try:
            storage.delete(storage_key)
        except Exception:
            logger.exception("failed to delete conversion result %s", storage_key)
            continue
        redis.zrem(_FILES_KEY, storage_key)
        removed.append(storage_key)
    return removed
