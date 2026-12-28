from __future__ import annotations

import logging
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from slicer_service.api.errors import ApiError
from slicer_service.config import Settings, get_settings
from slicer_service.convert.step import EXIT_NO_FACES, EXIT_NOT_STEP
from slicer_service.jobs.conversions import STEP_SUFFIX, remember_result, result_key
from slicer_service.jobs.download import download_signed_file
from slicer_service.process_guard import deprioritize, group_rss_mb, terminate_group
from slicer_service.runtime import get_storage

logger = logging.getLogger(__name__)


def _convert(source: Path, target: Path, settings: Settings) -> str | None:
    """Returns an error code, or None when `target` was written."""
    proc = subprocess.Popen(
        [sys.executable, "-m", "slicer_service.convert.step", str(source), str(target)],
        stdout=subprocess.DEVNULL,
        start_new_session=True,
    )
    deadline = time.monotonic() + settings.convert_max_execution_seconds
    try:
        deprioritize(proc)
        while True:
            try:
                returncode = proc.wait(timeout=0.5)
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() > deadline:
                    return "TIMEOUT"
                if settings.convert_max_rss_mb and group_rss_mb(proc.pid) > settings.convert_max_rss_mb:
                    return "OUT_OF_MEMORY"
    finally:
        terminate_group(proc)
    if returncode == EXIT_NOT_STEP:
        return "INVALID_FILE"
    if returncode == EXIT_NO_FACES:
        return "NO_FACES"
    if returncode != 0:
        logger.error("STEP converter exited with %s", returncode)
        return "CONVERT_ERROR"
    if target.stat().st_size > settings.job_max_file_bytes:
        return "RESULT_TOO_LARGE"
    return None


def run_conversion(conversion_id: str, file_url: str) -> str | None:
    settings = get_settings()
    Path(settings.job_temp_root).mkdir(parents=True, exist_ok=True)
    temp = Path(tempfile.mkdtemp(prefix="convert-", dir=settings.job_temp_root))
    try:
        try:
            _name, data = download_signed_file(
                file_url, settings, allowed=STEP_SUFFIX, max_bytes=settings.convert_max_file_bytes
            )
        except ApiError:
            logger.warning("conversion %s: download failed", conversion_id)
            return "DOWNLOAD_FAILED"
        source, target = temp / "model.step", temp / "model.stl"
        source.write_bytes(data)
        del data
        error = _convert(source, target, settings)
        if error is None:
            remember_result(settings, conversion_id)
            get_storage().put_bytes(result_key(conversion_id), target.read_bytes(), content_type="model/stl")
        return error
    finally:
        shutil.rmtree(temp, ignore_errors=True)
