"""Turn the add-on options into settings, prepare the database, start the services."""

from __future__ import annotations

import json
import os
import secrets
import sys
from pathlib import Path

DATA = Path(os.environ.get("ADDON_DATA_DIR", "/data"))
MIN_SECRET_LENGTH = 32
KEY_NAME = "website"
KEY_PERMISSIONS = ["convert:create", "jobs:cancel", "jobs:create", "jobs:read"]


def read_options() -> dict:
    options = json.loads((DATA / "options.json").read_text())
    for name in ("api_key", "callback_secret"):
        if len(options.get(name, "").strip()) < MIN_SECRET_LENGTH:
            sys.exit(f"Option {name} must be at least {MIN_SECRET_LENGTH} characters. See the Documentation tab.")
    if options["api_key"].strip() == options["callback_secret"].strip():
        sys.exit("Options api_key and callback_secret must be different.")
    return options


def pepper() -> str:
    path = DATA / "pepper"
    if not path.exists():
        path.touch(mode=0o600)
        path.write_text(secrets.token_hex(32))
    return path.read_text()


def settings_from(options: dict) -> dict[str, str]:
    host = options["website_host"].strip()
    return {
        "DATABASE_URL": f"sqlite:///{DATA}/slicer.db",
        "REDIS_URL": "redis://127.0.0.1:6379/0",
        "STORAGE_BACKEND": "local",
        "STORAGE_LOCAL_ROOT": str(DATA / "files"),
        "FILE_URL_ALLOWED_HOSTS": host,
        "CALLBACK_ALLOWED_HOSTS": host,
        "SLICER_CALLBACK_SECRET": options["callback_secret"].strip(),
        "SLICER_KEY_PEPPER": pepper(),
        # One worker for both, STEP first: a customer is watching that dialog.
        "WORKER_QUEUES": "convert,slicer",
        "JOB_MAX_RSS_MB": str(options["max_job_memory_mb"]),
    }


def ensure_website_key(secret: str) -> None:
    """One key with only what the website needs. Changing the option replaces it."""
    from sqlalchemy import select

    from slicer_service.auth.constants import DEFAULT_PRIORITY
    from slicer_service.auth.crypto import hash_api_key, key_prefix, new_key_id
    from slicer_service.config import get_settings
    from slicer_service.db.models import ApiKey
    from slicer_service.db.session import get_session_factory

    db = get_session_factory()()
    try:
        key = db.scalar(select(ApiKey).where(ApiKey.name == KEY_NAME))
        if key is None:
            key = ApiKey(key_id=new_key_id(), name=KEY_NAME, client_type="website")
            db.add(key)
        key.key_hash = hash_api_key(secret, get_settings().slicer_key_pepper)
        key.key_prefix = key_prefix(secret)
        key.permissions = KEY_PERMISSIONS
        key.priority = DEFAULT_PRIORITY["website"]
        # The website checks a waiting conversion every few seconds per customer.
        key.rate_limit_per_minute = 600
        key.rate_limit_per_hour = 20_000
        key.max_concurrent_jobs = 10
        key.enabled = True
        db.commit()
    finally:
        db.close()


def resume_interrupted_jobs() -> None:
    """The only worker is not running yet, so any job marked as running was cut off.
    Hand it back now rather than after the usual wait for a silent worker."""
    from datetime import UTC, datetime

    from sqlalchemy import update

    from slicer_service.config import get_settings
    from slicer_service.db.models import Job
    from slicer_service.db.session import get_session_factory
    from slicer_service.jobs.queue import recover_stale_jobs

    db = get_session_factory()()
    try:
        db.execute(update(Job).where(Job.status == "processing").values(heartbeat_at=datetime(2000, 1, 1, tzinfo=UTC)))
        db.execute(update(Job).where(Job.status == "queued").values(rq_enqueued_at=None))
        db.commit()
        recover_stale_jobs(db, get_settings())
    finally:
        db.close()


def main() -> None:
    options = read_options()
    os.environ.update(settings_from(options))
    from slicer_service.db.migrate import run_migrations

    run_migrations()
    ensure_website_key(options["api_key"].strip())
    resume_interrupted_jobs()
    token = (options.get("tunnel_token") or "").strip()
    if not token:
        print("tunnel_token is empty: the website cannot reach this add-on yet.", flush=True)
    os.environ["TUNNEL_TOKEN"] = token
    os.environ["RUN_TUNNEL"] = "true" if token else "false"
    os.execvp("supervisord", ["supervisord", "-c", "/addon/supervisord.conf"])


if __name__ == "__main__":
    main()
