from pathlib import Path

from slicer_service.config import Settings


def profiles_root(settings: Settings) -> Path:
    if settings.profiles_dir:
        return Path(settings.profiles_dir)
    return Path(__file__).resolve().parents[2] / "profiles"
