from slicer_service.auth.constants import DEFAULT_PRIORITY, SLICER_PERMISSIONS
from slicer_service.auth.crypto import hash_api_key, key_prefix, new_key_id
from slicer_service.config import Settings
from slicer_service.db.models import ApiKey
from slicer_service.profiles.seed import seed_profiles
from sqlalchemy import func, select
from sqlalchemy.orm import Session


def ensure_bootstrap_key(db: Session, settings: Settings) -> None:
    secret = settings.slicer_bootstrap_api_key.strip()
    if not secret:
        return
    count = db.scalar(select(func.count()).select_from(ApiKey)) or 0
    digest = hash_api_key(secret, settings.slicer_key_pepper)
    existing = db.scalar(select(ApiKey).where(ApiKey.key_hash == digest))
    if existing is not None:
        return
    if count > 0:
        return
    db.add(
        ApiKey(
            key_id=new_key_id(),
            name="bootstrap",
            client_type="admin",
            priority=DEFAULT_PRIORITY["admin"],
            key_hash=digest,
            key_prefix=key_prefix(secret),
            permissions=sorted(SLICER_PERMISSIONS),
            rate_limit_per_minute=settings.rate_limit_default_per_minute,
            rate_limit_per_hour=settings.rate_limit_default_per_hour,
            max_concurrent_jobs=settings.rate_limit_default_max_concurrent,
            enabled=True,
        )
    )
    db.commit()


def startup_data(db: Session, settings: Settings) -> None:
    seed_profiles(db)
    ensure_bootstrap_key(db, settings)
