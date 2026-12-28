from __future__ import annotations

import hashlib
import hmac
import json
import logging
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from slicer_service.config import Settings
from slicer_service.db.models import Job
from slicer_service.jobs.download import validate_remote_url

logger = logging.getLogger(__name__)


def callback_payload(job: Job) -> dict[str, Any] | None:
    job_id = job.client_job_id or job.job_id
    if job.status == "completed" and job.result_json:
        filament = job.result_json.get("filament_used_g")
        seconds = job.result_json.get("print_time_seconds")
        if not isinstance(filament, (int, float)) or not isinstance(seconds, (int, float)):
            return {
                "jobId": job_id,
                "status": "failed",
                "errorMessage": "slicer result missing metrics",
            }
        payload: dict[str, Any] = {
            "jobId": job_id,
            "status": "succeeded",
            "filamentGram": float(filament),
            "printTimeMin": max(1, int(round(float(seconds) / 60.0))),
        }
        support = job.result_json.get("support_filament_g")
        if isinstance(support, (int, float)):
            payload["supportGram"] = float(support)
        return payload
    if job.status == "failed":
        return {
            "jobId": job_id,
            "status": "failed",
            "errorMessage": job.error_message or "slicer failed",
        }
    return None


def sign_body(secret: str, raw_body: str) -> str:
    return hmac.new(secret.encode("utf-8"), raw_body.encode("utf-8"), hashlib.sha256).hexdigest()


def post_job_callback(job: Job, settings: Settings) -> None:
    if not job.callback_url:
        return
    payload = callback_payload(job)
    if payload is None:
        return
    if not settings.slicer_callback_secret:
        logger.warning("callback skipped because SLICER_CALLBACK_SECRET is empty")
        return
    try:
        validate_remote_url(job.callback_url, settings, kind="callbackUrl")
    except Exception:
        logger.warning("callback URL rejected for job %s", job.job_id)
        return
    raw_body = json.dumps(payload, separators=(",", ":"), ensure_ascii=False)
    request = Request(
        job.callback_url,
        data=raw_body.encode("utf-8"),
        method="POST",
        headers={
            "content-type": "application/json",
            "x-signature": sign_body(settings.slicer_callback_secret, raw_body),
            "User-Agent": "oneto3d-slicer",
        },
    )
    try:
        with urlopen(request, timeout=settings.callback_timeout_seconds) as response:
            if response.status >= 400:
                logger.warning("callback HTTP %s for job %s", response.status, job.job_id)
    except (HTTPError, URLError, TimeoutError, ValueError):
        logger.warning("callback delivery failed for job %s", job.job_id)
