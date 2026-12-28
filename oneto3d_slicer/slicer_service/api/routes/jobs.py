from fastapi import APIRouter, Depends, Header, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse, StreamingResponse
from sqlalchemy.orm import Session

from slicer_service.api.errors import ApiError
from slicer_service.auth.deps import require_permission
from slicer_service.config import Settings, get_settings
from slicer_service.db.models import ApiKey
from slicer_service.db.session import get_db
from slicer_service.jobs.service import cancel_job, create_job, create_job_from_url, get_job, job_public_dict
from slicer_service.jobs.sse import sse_iter
from slicer_service.runtime import enqueue_factory, get_storage

router = APIRouter()


def _parse_bool(value: str | bool | None, default: bool = True) -> bool:
    if value is None:
        return default
    if isinstance(value, bool):
        return value
    return str(value).lower() in {"1", "true", "yes", "on"}


def _created_response(db: Session, job, position: int, ahead: int) -> JSONResponse:
    body = job_public_dict(db, job, include_queue=True)
    body["position"] = position
    body["jobs_ahead"] = ahead
    body["priority"] = job.priority
    return JSONResponse(status_code=201, content=body)


@router.post("/v1/jobs")
async def create_job_route(
    request: Request,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    key: ApiKey = Depends(require_permission("jobs:create")),
):
    content_type = request.headers.get("content-type", "")
    enqueue = enqueue_factory(settings)
    storage = get_storage()
    if "application/json" in content_type:
        payload = await request.json()
        if not isinstance(payload, dict):
            raise ApiError(400, "INVALID_PARAMETER", "invalid request")
        profile = payload.get("profile") if isinstance(payload.get("profile"), dict) else {}
        file_url = payload.get("fileUrl") or payload.get("file_url")
        if not isinstance(file_url, str) or not file_url:
            raise ApiError(400, "INVALID_PARAMETER", "fileUrl is required")
        material = str(profile.get("material") or payload.get("material") or "")
        layer_height = profile.get("layerHeightMm", payload.get("layer_height"))
        infill = profile.get("infillPercent", payload.get("infill"))
        if layer_height is None or infill is None or not material:
            raise ApiError(400, "INVALID_PARAMETER", "material, layer height, and infill are required")
        printer = str(payload.get("printer") or settings.default_printer_profile)
        client_job_id = payload.get("jobId") or payload.get("job_id")
        callback_url = payload.get("callbackUrl") or payload.get("callback_url")
        # Downloading the file here would stop the API from answering anyone else.
        job, position, ahead = await run_in_threadpool(
            create_job_from_url,
            db,
            settings,
            storage,
            key,
            file_url=file_url,
            printer=printer,
            material=material,
            layer_height=float(layer_height),
            infill=float(infill),
            auto_support=_parse_bool(payload.get("autoSupport", payload.get("auto_support")), True),
            auto_orient=_parse_bool(payload.get("autoOrient", payload.get("auto_orient")), True),
            auto_arrange=_parse_bool(payload.get("autoArrange", payload.get("auto_arrange")), True),
            engine=payload.get("engine"),
            idempotency_key=idempotency_key or (str(client_job_id) if client_job_id else None),
            enqueue=enqueue,
            client_job_id=str(client_job_id) if client_job_id else None,
            callback_url=str(callback_url) if callback_url else None,
        )
        return _created_response(db, job, position, ahead)

    form = await request.form()
    upload = form.get("file")
    if upload is None or not hasattr(upload, "read"):
        raise ApiError(400, "INVALID_PARAMETER", "file is required")
    data = await upload.read()
    job, position, ahead = await run_in_threadpool(
        create_job,
        db,
        settings,
        storage,
        key,
        filename=getattr(upload, "filename", None) or "model.stl",
        data=data,
        printer=str(form.get("printer") or ""),
        material=str(form.get("material") or ""),
        layer_height=float(form.get("layer_height")),
        infill=float(form.get("infill")),
        auto_support=_parse_bool(form.get("auto_support"), True),
        auto_orient=_parse_bool(form.get("auto_orient"), True),
        auto_arrange=_parse_bool(form.get("auto_arrange"), True),
        engine=str(form.get("engine")) if form.get("engine") else None,
        idempotency_key=idempotency_key,
        enqueue=enqueue,
    )
    return _created_response(db, job, position, ahead)


@router.get("/v1/jobs/{job_id}")
def get_job_route(
    job_id: str,
    db: Session = Depends(get_db),
    key: ApiKey = Depends(require_permission("jobs:read")),
):
    job = get_job(db, key, job_id)
    return job_public_dict(db, job, include_queue=job.status == "queued")


@router.post("/v1/jobs/{job_id}/cancel")
def cancel_job_route(
    job_id: str,
    db: Session = Depends(get_db),
    key: ApiKey = Depends(require_permission("jobs:cancel")),
):
    job = cancel_job(db, key, job_id)
    return {"job_id": job.job_id, "status": job.status}


@router.get("/v1/jobs/{job_id}/events")
def job_events(
    job_id: str,
    request: Request,
    db: Session = Depends(get_db),
    key: ApiKey = Depends(require_permission("jobs:read")),
):
    get_job(db, key, job_id)
    last = request.headers.get("last-event-id")
    after = int(last) if last and last.isdigit() else 0

    def gen():
        yield from sse_iter(job_id, after_seq=after)

    return StreamingResponse(gen(), media_type="text/event-stream")
