from slicer_service.config import Settings, get_settings
from slicer_service.storage.local_fs import LocalFsStorage
from slicer_service.storage.memory import MemoryStorage
from slicer_service.storage.s3 import S3Storage

_storage = None


def get_storage():
    global _storage
    if _storage is None:
        settings = get_settings()
        if settings.storage_backend == "memory":
            _storage = MemoryStorage()
        elif settings.storage_backend == "local":
            _storage = LocalFsStorage(settings)
        else:
            _storage = S3Storage(settings)
    return _storage


def set_storage(storage) -> None:
    global _storage
    _storage = storage


def reset_storage() -> None:
    global _storage
    _storage = None


def enqueue_factory(settings: Settings):
    def _enqueue(job_id: str) -> None:
        from slicer_service.jobs.rq_bridge import enqueue_job_id

        enqueue_job_id(settings, job_id)

    return _enqueue
