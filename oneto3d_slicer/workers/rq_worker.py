import logging

from rq import Queue, Worker

from slicer_service.config import Settings, get_settings
from slicer_service.jobs.conversions import redis_connection
from slicer_service.orca.probe import probe_orca

logger = logging.getLogger(__name__)


def main() -> None:
    settings = get_settings()
    names = [name.strip() for name in settings.worker_queues.split(",") if name.strip()]
    if settings.rq_queue_name in names:
        _log_orca(settings)
    redis = redis_connection(settings)
    Worker([Queue(name, connection=redis) for name in names], connection=redis).work(with_scheduler=False)


def _log_orca(settings: Settings) -> None:
    try:
        info = probe_orca(settings.orcaslicer_bin)
        logger.info(
            "Orca probe ok bin=%s version=%s",
            settings.orcaslicer_bin,
            info.version or "unknown",
        )
    except Exception:
        logger.exception(
            "Orca probe failed bin=%s (worker will still start)",
            settings.orcaslicer_bin,
        )


if __name__ == "__main__":
    main()
