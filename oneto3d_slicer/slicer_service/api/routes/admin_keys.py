from datetime import UTC, datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from slicer_service.api.errors import ApiError
from slicer_service.auth.constants import CLIENT_TYPES, DEFAULT_PRIORITY, SLICER_PERMISSIONS
from slicer_service.auth.crypto import hash_api_key, key_prefix, new_key_id, new_secret
from slicer_service.auth.deps import require_permission
from slicer_service.config import Settings, get_settings
from slicer_service.db.models import ApiKey, AuditLog
from slicer_service.db.session import get_db

router = APIRouter()


class CreateKeyBody(BaseModel):
    name: str
    client_type: str
    permissions: list[str]
    priority: int | None = None
    rate_limit_per_minute: int | None = None
    rate_limit_per_hour: int | None = None
    max_concurrent_jobs: int | None = None
    expires_at: datetime | None = None
    enabled: bool = True


def _public(key: ApiKey, secret: str | None = None) -> dict:
    body = {
        "key_id": key.key_id,
        "name": key.name,
        "client_type": key.client_type,
        "priority": key.priority,
        "permissions": key.permissions,
        "key_prefix": key.key_prefix,
        "rate_limit_per_minute": key.rate_limit_per_minute,
        "rate_limit_per_hour": key.rate_limit_per_hour,
        "max_concurrent_jobs": key.max_concurrent_jobs,
        "enabled": key.enabled,
        "revoked_at": key.revoked_at.isoformat() if key.revoked_at else None,
        "expires_at": key.expires_at.isoformat() if key.expires_at else None,
        "created_at": key.created_at.isoformat() if key.created_at else None,
        "last_used_at": key.last_used_at.isoformat() if key.last_used_at else None,
    }
    if secret is not None:
        body["secret"] = secret
    return body


def _limits(settings: Settings, client_type: str, body: CreateKeyBody) -> tuple[int, int, int]:
    if client_type == "public":
        per_min = settings.rate_limit_public_per_minute
        per_hour = settings.rate_limit_public_per_hour
        concurrent = settings.rate_limit_public_max_concurrent
    else:
        per_min = settings.rate_limit_default_per_minute
        per_hour = settings.rate_limit_default_per_hour
        concurrent = settings.rate_limit_default_max_concurrent
    return (
        body.rate_limit_per_minute or per_min,
        body.rate_limit_per_hour or per_hour,
        body.max_concurrent_jobs or concurrent,
    )


@router.get("/v1/admin/api-keys")
def list_keys(
    db: Session = Depends(get_db),
    _key: ApiKey = Depends(require_permission("api_keys:read")),
):
    rows = db.scalars(select(ApiKey).order_by(ApiKey.created_at.desc())).all()
    return {"items": [_public(row) for row in rows]}


@router.post("/v1/admin/api-keys")
def create_key(
    body: CreateKeyBody,
    db: Session = Depends(get_db),
    actor: ApiKey = Depends(require_permission("api_keys:create")),
    settings: Settings = Depends(get_settings),
):
    if body.client_type not in CLIENT_TYPES:
        raise ApiError(400, "INVALID_PARAMETER", "invalid client_type")
    unknown = set(body.permissions) - SLICER_PERMISSIONS
    if unknown:
        raise ApiError(400, "INVALID_PARAMETER", "unknown permission")
    secret = new_secret()
    per_min, per_hour, concurrent = _limits(settings, body.client_type, body)
    row = ApiKey(
        key_id=new_key_id(),
        name=body.name,
        client_type=body.client_type,
        priority=body.priority if body.priority is not None else DEFAULT_PRIORITY[body.client_type],
        key_hash=hash_api_key(secret, settings.slicer_key_pepper),
        key_prefix=key_prefix(secret),
        permissions=body.permissions,
        rate_limit_per_minute=per_min,
        rate_limit_per_hour=per_hour,
        max_concurrent_jobs=concurrent,
        enabled=body.enabled,
        expires_at=body.expires_at,
    )
    db.add(row)
    db.add(
        AuditLog(
            actor_key_id=actor.key_id,
            action="api_key.create",
            target_type="api_key",
            target_id=row.key_id,
        )
    )
    db.commit()
    db.refresh(row)
    return _public(row, secret)


@router.get("/v1/admin/api-keys/{key_id}")
def get_key(
    key_id: str,
    db: Session = Depends(get_db),
    _key: ApiKey = Depends(require_permission("api_keys:read")),
):
    row = db.get(ApiKey, key_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "api key not found")
    return _public(row)


@router.post("/v1/admin/api-keys/{key_id}/revoke")
def revoke_key(
    key_id: str,
    db: Session = Depends(get_db),
    actor: ApiKey = Depends(require_permission("api_keys:revoke")),
):
    row = db.get(ApiKey, key_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "api key not found")
    row.revoked_at = datetime.now(UTC)
    row.enabled = False
    db.add(AuditLog(actor_key_id=actor.key_id, action="api_key.revoke", target_type="api_key", target_id=key_id))
    db.commit()
    db.refresh(row)
    return _public(row)


@router.post("/v1/admin/api-keys/{key_id}/rotate")
def rotate_key(
    key_id: str,
    db: Session = Depends(get_db),
    actor: ApiKey = Depends(require_permission("api_keys:rotate")),
    settings: Settings = Depends(get_settings),
):
    row = db.get(ApiKey, key_id)
    if row is None:
        raise ApiError(404, "NOT_FOUND", "api key not found")
    secret = new_secret()
    row.key_hash = hash_api_key(secret, settings.slicer_key_pepper)
    row.key_prefix = key_prefix(secret)
    db.add(AuditLog(actor_key_id=actor.key_id, action="api_key.rotate", target_type="api_key", target_id=key_id))
    db.commit()
    db.refresh(row)
    return _public(row, secret)
