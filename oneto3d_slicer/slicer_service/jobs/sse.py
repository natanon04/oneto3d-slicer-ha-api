from __future__ import annotations

import json
import time

from slicer_service.db.models import Job, JobLog
from slicer_service.db.session import get_session_factory
from slicer_service.jobs.service import job_public_dict
from sqlalchemy import select


def _format(seq: int, payload: dict) -> str:
    return f"id: {seq}\nevent: job\ndata: {json.dumps(payload)}\n\n"


def _heartbeat() -> str:
    return ": keep-alive\n\n"


def _payload_for_job(db, job: Job) -> dict:
    payload = job_public_dict(db, job, include_queue=job.status == "queued")
    if job.status == "failed":
        payload["error"] = {"code": job.error_code, "message": job.error_message}
    return payload


def sse_iter(job_id: str, after_seq: int = 0, poll_seconds: float | None = None):
    from slicer_service.config import get_settings

    settings = get_settings()
    poll_seconds = settings.sse_poll_seconds if poll_seconds is None else poll_seconds
    Session = get_session_factory()
    seen = after_seq
    last_emitted_status: str | None = None

    while True:
        db = Session()
        emitted = False
        try:
            job = db.get(Job, job_id)
            if job is None:
                return
            logs = db.scalars(
                select(JobLog).where(JobLog.job_id == job_id, JobLog.seq > seen).order_by(JobLog.seq)
            ).all()
            for log in logs:
                yield _format(log.seq, _payload_for_job(db, job))
                seen = log.seq
                last_emitted_status = job.status
                emitted = True

            if not logs and (last_emitted_status is None or last_emitted_status != job.status):
                seen += 1
                yield _format(seen, _payload_for_job(db, job))
                last_emitted_status = job.status
                emitted = True

            if job.status in {"completed", "failed", "cancelled"}:
                return
        finally:
            db.close()

        if not emitted:
            yield _heartbeat()
        time.sleep(poll_seconds)
