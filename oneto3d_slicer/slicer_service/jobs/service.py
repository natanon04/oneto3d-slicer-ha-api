from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime
from pathlib import Path

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from slicer_service.api.errors import ApiError
from slicer_service.config import Settings
from slicer_service.db.models import ApiKey, Job, Profile, ProfileVersion
from slicer_service.jobs.download import download_signed_file, validate_remote_url
from slicer_service.jobs.ids import new_job_id
from slicer_service.jobs.logs import append_log
from slicer_service.jobs.position import compute_jobs_ahead, queue_position
from slicer_service.jobs.queue import try_dispatch
from slicer_service.storage.base import Storage

ALLOWED_SUFFIX = {".stl", ".3mf"}
CLIENT_JOB_ID_PATTERN = r"^[A-Za-z0-9_-]{1,64}$"


def _latest_version(db: Session, profile_id: str) -> ProfileVersion:
    row = db.scalar(
        select(ProfileVersion)
        .where(ProfileVersion.profile_id == profile_id)
        .order_by(ProfileVersion.id.desc())
        .limit(1)
    )
    if row is None:
        raise ApiError(400, "PROFILE_NOT_FOUND", f"profile not found: {profile_id}")
    return row


def _validate_runtime(db: Session, printer: str, material: str, layer_height: float, infill: float) -> tuple[Profile, Profile, ProfileVersion, ProfileVersion]:
    printer_row = db.get(Profile, printer)
    material_row = db.get(Profile, material.lower()) or db.get(Profile, material)
    if printer_row is None or printer_row.kind != "printer":
        raise ApiError(400, "PROFILE_NOT_FOUND", "printer profile not found")
    if material_row is None or material_row.kind != "material":
        raise ApiError(400, "PROFILE_NOT_FOUND", "material profile not found")
    if infill < 0 or infill > 100:
        raise ApiError(400, "INVALID_PARAMETER", "infill must be between 0 and 100")
    allowed = printer_row.layer_heights or []
    if allowed and layer_height not in allowed:
        raise ApiError(400, "INVALID_PARAMETER", "layer_height is not supported for this printer/nozzle")
    return printer_row, material_row, _latest_version(db, printer_row.profile_id), _latest_version(db, material_row.profile_id)


def create_job(
    db: Session,
    settings: Settings,
    storage: Storage,
    key: ApiKey,
    *,
    filename: str,
    data: bytes,
    printer: str,
    material: str,
    layer_height: float,
    infill: float,
    auto_support: bool,
    auto_orient: bool,
    auto_arrange: bool,
    engine: str | None,
    idempotency_key: str | None,
    enqueue,
    client_job_id: str | None = None,
    callback_url: str | None = None,
) -> tuple[Job, int, int]:
    if idempotency_key:
        existing = db.scalar(
            select(Job).where(Job.api_key_id == key.key_id, Job.idempotency_key == idempotency_key)
        )
        if existing is not None:
            ahead = compute_jobs_ahead(db, existing)
            return existing, queue_position(ahead), ahead
    if client_job_id:
        if not re.fullmatch(CLIENT_JOB_ID_PATTERN, client_job_id):
            raise ApiError(400, "INVALID_PARAMETER", "jobId must be alphanumeric")
        existing_client = db.scalar(select(Job).where(Job.client_job_id == client_job_id, Job.api_key_id == key.key_id))
        if existing_client is not None:
            ahead = compute_jobs_ahead(db, existing_client)
            return existing_client, queue_position(ahead), ahead
        if db.get(Job, client_job_id) is not None:
            raise ApiError(409, "INVALID_PARAMETER", "jobId already exists")
    if callback_url:
        validate_remote_url(callback_url, settings, kind="callbackUrl")

    suffix = Path(filename).suffix.lower()
    if suffix not in ALLOWED_SUFFIX:
        raise ApiError(400, "UNSUPPORTED_FORMAT", "only .stl and .3mf are supported")
    if len(data) > settings.job_max_file_bytes:
        raise ApiError(400, "INVALID_FILE", "file exceeds size limit")
    if not data:
        raise ApiError(400, "INVALID_FILE", "empty file")

    processing = int(
        db.scalar(select(func.count()).where(Job.status == "processing", Job.api_key_id == key.key_id)) or 0
    )
    if processing >= key.max_concurrent_jobs:
        raise ApiError(429, "RATE_LIMITED", "max concurrent jobs reached")

    _printer, material_row, printer_ver, material_ver = _validate_runtime(
        db, printer, material, layer_height, infill
    )

    job_id = client_job_id or new_job_id()
    storage_key = f"jobs/{job_id}/input/model{suffix}"
    storage.put_bytes(storage_key, data)
    now = datetime.now(UTC)
    job = Job(
        job_id=job_id,
        status="queued",
        priority=key.priority,
        api_key_id=key.key_id,
        client_type=key.client_type,
        idempotency_key=idempotency_key,
        filename=Path(filename).name,
        file_size=len(data),
        sha256=hashlib.sha256(data).hexdigest(),
        input_storage_key=storage_key,
        client_job_id=client_job_id,
        callback_url=callback_url,
        printer_profile=_printer.profile_id,
        printer_profile_version=printer_ver.version,
        material_profile=material_row.profile_id,
        material_profile_version=material_ver.version,
        layer_height=layer_height,
        infill=infill,
        auto_support=auto_support,
        auto_orient=auto_orient,
        auto_arrange=auto_arrange,
        engine=engine or settings.slicer_engine,
        queued_at=now,
        created_at=now,
    )
    db.add(job)
    db.flush()
    append_log(db, job.job_id, "job_created", {"status": "queued"})
    db.commit()
    db.refresh(job)
    try_dispatch(db, settings, enqueue)
    db.refresh(job)
    ahead = compute_jobs_ahead(db, job)
    return job, queue_position(ahead), ahead


def create_job_from_url(
    db: Session,
    settings: Settings,
    storage: Storage,
    key: ApiKey,
    *,
    file_url: str,
    printer: str,
    material: str,
    layer_height: float,
    infill: float,
    auto_support: bool,
    auto_orient: bool,
    auto_arrange: bool,
    engine: str | None,
    idempotency_key: str | None,
    enqueue,
    client_job_id: str | None,
    callback_url: str | None,
) -> tuple[Job, int, int]:
    if idempotency_key:
        existing = db.scalar(
            select(Job).where(Job.api_key_id == key.key_id, Job.idempotency_key == idempotency_key)
        )
        if existing is not None:
            ahead = compute_jobs_ahead(db, existing)
            return existing, queue_position(ahead), ahead
    if client_job_id:
        existing_client = db.scalar(
            select(Job).where(Job.client_job_id == client_job_id, Job.api_key_id == key.key_id)
        )
        if existing_client is not None:
            ahead = compute_jobs_ahead(db, existing_client)
            return existing_client, queue_position(ahead), ahead
    filename, data = download_signed_file(file_url, settings)
    return create_job(
        db,
        settings,
        storage,
        key,
        filename=filename,
        data=data,
        printer=printer,
        material=material,
        layer_height=layer_height,
        infill=infill,
        auto_support=auto_support,
        auto_orient=auto_orient,
        auto_arrange=auto_arrange,
        engine=engine,
        idempotency_key=idempotency_key,
        enqueue=enqueue,
        client_job_id=client_job_id,
        callback_url=callback_url,
    )


def get_job(db: Session, key: ApiKey, job_id: str) -> Job:
    job = db.get(Job, job_id)
    if job is None:
        job = db.scalar(select(Job).where(Job.client_job_id == job_id))
    if job is None:
        raise ApiError(404, "NOT_FOUND", "job not found")
    if key.client_type != "internal" and job.api_key_id != key.key_id:
        raise ApiError(404, "NOT_FOUND", "job not found")
    return job


def cancel_job(db: Session, key: ApiKey, job_id: str) -> Job:
    if "jobs:cancel" not in (key.permissions or []):
        raise ApiError(403, "FORBIDDEN", "missing permission")
    job = get_job(db, key, job_id)
    if job.status in {"completed", "failed", "cancelled"}:
        raise ApiError(409, "INVALID_PARAMETER", "job cannot be cancelled")
    now = datetime.now(UTC)
    job.status = "cancelled"
    if job.failed_at is None and job.completed_at is None:
        job.failed_at = now
    append_log(db, job.job_id, "cancelled", {"status": "cancelled"})
    db.commit()
    db.refresh(job)
    return job


def job_public_dict(db: Session, job: Job, *, include_queue: bool = False) -> dict:
    body: dict = {"job_id": job.job_id, "status": job.status}
    if job.status == "queued" or include_queue:
        ahead = compute_jobs_ahead(db, job)
        body["position"] = queue_position(ahead)
        body["jobs_ahead"] = ahead
        body["priority"] = job.priority
    if job.status == "completed" and job.result_json:
        body["result"] = job.result_json
        if job.slicer_name:
            body["slicer"] = {"name": job.slicer_name, "version": job.slicer_version}
    if job.status == "failed":
        body["error"] = {"code": job.error_code, "message": job.error_message}
    return body
