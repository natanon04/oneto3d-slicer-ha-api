from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from slicer_service.config import Settings
from slicer_service.db.models import Job
from slicer_service.storage.base import Storage

logger = logging.getLogger(__name__)

_TERMINAL_STATUSES = frozenset({"completed", "failed", "cancelled"})


def retention_anchor(job: Job) -> datetime | None:
    if job.status not in _TERMINAL_STATUSES:
        return None
    anchor = job.completed_at or job.failed_at or job.created_at
    if anchor is None:
        return None
    if anchor.tzinfo is None:
        return anchor.replace(tzinfo=UTC)
    return anchor


def purge_expired_job_files(
    db: Session,
    settings: Settings,
    storage: Storage,
    *,
    now: datetime | None = None,
) -> list[str]:
    """Delete expired job objects from storage. Job rows are kept."""
    current = now or datetime.now(UTC)
    if current.tzinfo is None:
        current = current.replace(tzinfo=UTC)
    ttl = settings.job_file_ttl_seconds
    removed: list[str] = []
    jobs = db.scalars(select(Job).where(Job.status.in_(_TERMINAL_STATUSES))).all()
    for job in jobs:
        anchor = retention_anchor(job)
        if anchor is None:
            continue
        if (current - anchor).total_seconds() < ttl:
            continue
        for key in (job.input_storage_key, job.output_storage_key):
            if not key:
                continue
            try:
                if not storage.exists(key):
                    continue
                storage.delete(key)
                removed.append(key)
            except Exception:
                logger.exception("failed to delete storage object key=%s job=%s", key, job.job_id)
    return removed
