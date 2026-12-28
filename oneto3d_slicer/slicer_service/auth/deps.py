from datetime import UTC, datetime

from fastapi import Depends, Request
from sqlalchemy import select
from sqlalchemy.orm import Session

from slicer_service.api.errors import ApiError
from slicer_service.auth.crypto import hash_api_key
from slicer_service.auth.rate_limit import allow
from slicer_service.config import Settings, get_settings
from slicer_service.db.models import ApiKey
from slicer_service.db.session import get_db


def extract_secret(request: Request) -> str:
    bearer = request.headers.get("authorization")
    header_key = request.headers.get("x-api-key")
    secret = None
    if bearer and bearer.lower().startswith("bearer "):
        secret = bearer[7:].strip()
    if header_key:
        if secret and secret != header_key:
            raise ApiError(401, "UNAUTHORIZED", "conflicting API key headers")
        secret = header_key.strip()
    if not secret:
        raise ApiError(401, "UNAUTHORIZED", "missing API key")
    return secret


def get_api_key(
    request: Request,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ApiKey:
    secret = extract_secret(request)
    digest = hash_api_key(secret, settings.slicer_key_pepper)
    key = db.scalar(select(ApiKey).where(ApiKey.key_hash == digest))
    if key is None:
        raise ApiError(401, "UNAUTHORIZED", "invalid API key")
    if not key.enabled or key.revoked_at is not None:
        raise ApiError(401, "UNAUTHORIZED", "API key revoked or disabled")
    if key.expires_at is not None:
        exp = key.expires_at
        if exp.tzinfo is None:
            exp = exp.replace(tzinfo=UTC)
        if exp < datetime.now(UTC):
            raise ApiError(401, "UNAUTHORIZED", "API key expired")
    if not allow(key.key_id, key.rate_limit_per_minute, key.rate_limit_per_hour):
        raise ApiError(429, "RATE_LIMITED", "rate limit exceeded")
    key.last_used_at = datetime.now(UTC)
    db.commit()
    db.refresh(key)
    return key


def require_permission(permission: str):
    def _inner(key: ApiKey = Depends(get_api_key)) -> ApiKey:
        if permission not in (key.permissions or []):
            raise ApiError(403, "FORBIDDEN", "missing permission")
        return key

    return _inner
