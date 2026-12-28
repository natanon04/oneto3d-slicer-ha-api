from pathlib import Path

from slicer_service.config import Settings


class LocalFsStorage:
    """Shared-path object storage for local Docker Compose (API + worker volume mount)."""

    def __init__(self, settings: Settings) -> None:
        self._root = Path(settings.storage_local_root).resolve()

    def _path(self, key: str) -> Path:
        safe = key.lstrip("/").replace("..", "_")
        return self._root / safe

    def put_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> None:
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    def get_bytes(self, key: str) -> bytes:
        return self._path(key).read_bytes()

    def exists(self, key: str) -> bool:
        return self._path(key).is_file()

    def delete(self, key: str) -> None:
        path = self._path(key)
        if path.is_file():
            path.unlink()

    def ping(self) -> None:
        self._root.mkdir(parents=True, exist_ok=True)
