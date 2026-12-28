"""How busy this machine is, so the website can send work to another one."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, Depends
from redis import Redis
from rq import Queue, Worker
from rq.registry import StartedJobRegistry
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from slicer_service.auth.deps import require_permission
from slicer_service.config import Settings, get_settings
from slicer_service.db.models import ApiKey, Job
from slicer_service.db.session import get_db
from slicer_service.jobs.conversions import redis_connection
from slicer_service.profiles.paths import profiles_root

router = APIRouter()


@lru_cache
def code_version() -> str:
    """Fingerprint of the code and print profiles: two machines that differ here
    may price the same file differently."""
    package = Path(__file__).resolve().parents[2]
    digest = hashlib.sha256()
    for root, pattern in ((package, "*.py"), (Path(profiles_root(get_settings())), "*.json")):
        for path in sorted(root.rglob(pattern)):
            digest.update(path.relative_to(root).as_posix().encode())
            digest.update(path.read_bytes())
    return digest.hexdigest()[:12]


def _age(moment: datetime | None) -> float:
    if moment is None:
        return 0
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=UTC)
    return round(max(0.0, (datetime.now(UTC) - moment).total_seconds()), 1)


def _workers(redis: Redis, name: str) -> int:
    return Worker.count(queue=Queue(name, connection=redis))


@router.get("/v1/load")
def load(
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    _key: ApiKey = Depends(require_permission("jobs:read")),
) -> dict:
    redis = redis_connection(settings)
    waiting, oldest = db.execute(
        select(func.count(), func.min(Job.queued_at)).where(Job.status == "queued")
    ).one()
    started = db.scalar(select(func.min(Job.started_at)).where(Job.status == "processing"))
    convert = Queue(settings.convert_queue_name, connection=redis)
    return {
        "version": code_version(),
        "slicing": {
            "workers": _workers(redis, settings.rq_queue_name),
            "waiting": waiting,
            "oldest_wait_seconds": _age(oldest),
            "active_seconds": _age(started),
        },
        "converting": {
            "workers": _workers(redis, settings.convert_queue_name),
            "waiting": convert.count,
            "active": len(StartedJobRegistry(queue=convert)),
        },
    }
