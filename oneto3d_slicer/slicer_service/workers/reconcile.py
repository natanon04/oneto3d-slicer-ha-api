import logging
import threading
import time

from slicer_service.config import Settings
from slicer_service.db.session import get_session_factory
from slicer_service.jobs.conversions import purge_expired_results
from slicer_service.jobs.queue import recover_stale_jobs, try_dispatch
from slicer_service.jobs.retention import purge_expired_job_files
from slicer_service.runtime import get_storage

logger = logging.getLogger(__name__)


def reconcile_once(settings: Settings, enqueue) -> None:
    db = get_session_factory()()
    try:
        try:
            recover_stale_jobs(db, settings)
            try_dispatch(db, settings, enqueue)
        except Exception:
            logger.exception("reconcile queue step failed")
        try:
            purge_expired_job_files(db, settings, get_storage())
        except Exception:
            logger.exception("reconcile retention purge failed")
        try:
            purge_expired_results(settings, get_storage())
        except Exception:
            logger.exception("reconcile conversion purge failed")
    finally:
        db.close()


def start_reconciler(settings: Settings, enqueue, interval: float = 5.0) -> threading.Thread:
    def loop() -> None:
        while True:
            reconcile_once(settings, enqueue)
            time.sleep(interval)

    thread = threading.Thread(target=loop, name="slicer-reconciler", daemon=True)
    thread.start()
    return thread
