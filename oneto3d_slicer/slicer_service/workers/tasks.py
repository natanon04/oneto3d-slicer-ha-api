from __future__ import annotations

import logging
import shutil
import subprocess
import threading
import time
from datetime import UTC, datetime
from pathlib import Path

from slicer_service.config import get_settings
from slicer_service.db.models import Job, ProfileVersion
from slicer_service.db.session import get_session_factory
from slicer_service.jobs.callback import post_job_callback
from slicer_service.jobs.logs import append_log
from slicer_service.orca.argv import UnsupportedEngineFlag, build_slice_argv
from slicer_service.orca.preset_manifest import resolve_orca_preset_paths
from slicer_service.orca.parse import find_output_files, parse_slice_outputs
from slicer_service.orca.probe import probe_orca, wrap_orca_argv
from slicer_service.orca.three_mf import ThreeMfError, strip_to_mesh
from slicer_service.process_guard import deprioritize, group_rss_mb, terminate_group
from slicer_service.profiles.paths import profiles_root
from slicer_service.runtime import get_storage

logger = logging.getLogger(__name__)

# Orca prints the reason it gave up last, so the tail is the useful part.
ORCA_OUTPUT_TAIL_CHARS = 8000


def _storage():
    return get_storage()


def _start_output_reader(proc: subprocess.Popen[str], chunks: list[str]) -> threading.Thread:
    def _read() -> None:
        if proc.stdout is None:
            return
        try:
            for line in proc.stdout:
                chunks.append(line)
        except (ValueError, OSError):
            pass

    thread = threading.Thread(target=_read, name="orca-stdout-reader", daemon=True)
    thread.start()
    return thread


def _log_orca_failure(db, job: Job, returncode: int | None, output: str) -> None:
    """Keep Orca's own output for staff. Job logs are internal: the API and the
    callback only ever send the generic error_message."""
    # Postgres rejects NUL characters in text.
    tail = output.replace("\x00", "")[-ORCA_OUTPUT_TAIL_CHARS:]
    append_log(
        db,
        job.job_id,
        "orca_output",
        {
            "returncode": returncode,
            "output_tail": tail,
            "truncated": len(output) > ORCA_OUTPUT_TAIL_CHARS,
        },
    )
    logger.error("orca failed for job %s (exit %s):\n%s", job.job_id, returncode, tail)


def _wait_for_process(
    proc: subprocess.Popen[str],
    reader: threading.Thread,
    stdout_chunks: list[str],
    *,
    db,
    job: Job,
    deadline: float,
    max_rss_mb: int,
) -> tuple[int, str]:
    next_memory_check = 0.0
    while proc.poll() is None:
        db.refresh(job)
        if job.status == "cancelled":
            terminate_group(proc)
            reader.join(timeout=5)
            return proc.returncode or -1, "".join(stdout_chunks)
        if time.time() > deadline:
            terminate_group(proc)
            reader.join(timeout=5)
            _log_orca_failure(db, job, proc.returncode, "".join(stdout_chunks))
            _fail(db, job, "TIMEOUT", "max execution time exceeded", retryable=False)
            return proc.returncode or -1, "".join(stdout_chunks)
        if max_rss_mb and time.time() >= next_memory_check:
            next_memory_check = time.time() + 1
            if group_rss_mb(proc.pid) > max_rss_mb:
                terminate_group(proc)
                reader.join(timeout=5)
                _log_orca_failure(db, job, proc.returncode, "".join(stdout_chunks))
                _fail(db, job, "OUT_OF_MEMORY", "slicing needs too much memory", retryable=False)
                return proc.returncode or -1, "".join(stdout_chunks)
        job.heartbeat_at = datetime.now(UTC)
        db.commit()
        time.sleep(0.2)
    reader.join(timeout=30)
    return proc.wait(), "".join(stdout_chunks)


def run_job(job_id: str) -> None:
    settings = get_settings()
    Session = get_session_factory()
    db = Session()
    temp: Path | None = None
    proc: subprocess.Popen[str] | None = None
    try:
        job = db.get(Job, job_id)
        if job is None or job.status != "queued":
            return
        now = datetime.now(UTC)
        job.status = "processing"
        job.started_at = now
        job.heartbeat_at = now
        job.worker_id = f"worker:{job_id}"
        append_log(db, job.job_id, "worker_started", {"status": "processing"})
        db.commit()

        temp = Path(settings.job_temp_root) / job.job_id
        input_dir = temp / "input"
        output_dir = temp / "out"
        input_dir.mkdir(parents=True, exist_ok=True)
        output_dir.mkdir(parents=True, exist_ok=True)

        storage = _storage()
        suffix = Path(job.filename).suffix.lower() or ".stl"
        input_path = input_dir / f"model{suffix}"
        input_path.write_bytes(storage.get_bytes(job.input_storage_key))
        if suffix == ".3mf":
            mesh_path = input_dir / "mesh.3mf"
            try:
                strip_to_mesh(input_path, mesh_path)
            except ThreeMfError as exc:
                append_log(db, job.job_id, "invalid_3mf", {"reason": str(exc)})
                _fail(db, job, "INVALID_FILE", "3mf file could not be read", retryable=False)
                return
            input_path = mesh_path

        printer_ver = (
            db.query(ProfileVersion)
            .filter_by(profile_id=job.printer_profile, version=job.printer_profile_version)
            .one()
        )
        material_ver = (
            db.query(ProfileVersion)
            .filter_by(profile_id=job.material_profile, version=job.material_profile_version)
            .one()
        )
        root = profiles_root(settings)
        printer_json = root / printer_ver.file_relpath
        material_json = root / material_ver.file_relpath
        process_json = None
        bundled = resolve_orca_preset_paths(
            settings,
            printer_profile=job.printer_profile,
            material_profile=job.material_profile,
            layer_height=float(job.layer_height),
        )
        if bundled is not None:
            printer_json = bundled.printer_json
            material_json = bundled.filament_json
            process_json = bundled.process_json

        try:
            probe = probe_orca(settings.orcaslicer_bin)
            argv = build_slice_argv(
                probe,
                job,
                input_path,
                printer_json,
                material_json,
                output_dir,
                process_json=process_json,
            )
        except (FileNotFoundError, UnsupportedEngineFlag) as exc:
            _fail(db, job, "SLICER_ERROR", str(exc), retryable=False)
            return

        job.slicer_name = "OrcaSlicer"
        job.slicer_version = probe.version
        db.commit()

        stdout_chunks: list[str] = []
        proc = subprocess.Popen(
            wrap_orca_argv(argv),
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
            # An undecodable byte would otherwise stop the reader and lose the output.
            encoding="utf-8",
            errors="replace",
            start_new_session=True,
        )
        deprioritize(proc)
        reader = _start_output_reader(proc, stdout_chunks)
        deadline = time.time() + settings.job_max_execution_seconds
        returncode, stdout = _wait_for_process(
            proc,
            reader,
            stdout_chunks,
            db=db,
            job=job,
            deadline=deadline,
            max_rss_mb=settings.job_max_rss_mb,
        )
        proc = None

        db.refresh(job)
        if job.status == "cancelled":
            return
        if job.status == "failed" and job.error_code in {"TIMEOUT", "OUT_OF_MEMORY"}:
            return

        if returncode != 0:
            _log_orca_failure(db, job, returncode, stdout)
            _fail(db, job, "SLICER_ERROR", "slicer process failed", retryable=False)
            return

        outputs = find_output_files(output_dir)
        try:
            result = parse_slice_outputs(outputs, stdout)
        except ValueError as exc:
            _log_orca_failure(db, job, returncode, stdout)
            _fail(db, job, "SLICER_ERROR", str(exc), retryable=False)
            return

        gcode = next((p for p in outputs if p.suffix == ".gcode"), outputs[0] if outputs else None)
        if gcode is not None:
            key = f"jobs/{job.job_id}/output/result.gcode"
            storage.put_bytes(key, gcode.read_bytes(), content_type="text/plain")
            job.output_storage_key = key

        job.result_json = result
        job.status = "completed"
        job.completed_at = datetime.now(UTC)
        append_log(db, job.job_id, "completed", {"status": "completed"})
        db.commit()
        post_job_callback(job, settings)
        _cleanup_job_files(storage, job)
    except Exception:
        logger.exception("job failed")
        job = db.get(Job, job_id)
        if job is not None and job.status == "processing":
            _fail(db, job, "WORKER_ERROR", "worker exception", retryable=True)
    finally:
        if proc is not None and proc.poll() is None:
            terminate_group(proc)
        if temp is not None:
            shutil.rmtree(temp, ignore_errors=True)
        db.close()


def _fail(db, job: Job, code: str, message: str, retryable: bool) -> None:
    settings = get_settings()
    now = datetime.now(UTC)
    if retryable and job.retry_count < settings.job_max_retries:
        job.retry_count += 1
        job.status = "queued"
        job.queued_at = now
        job.rq_enqueued_at = None
        job.worker_id = None
        append_log(db, job.job_id, "requeued", {"error_code": code})
    else:
        job.status = "failed"
        job.failed_at = now
        job.error_code = code
        job.error_message = message
        append_log(db, job.job_id, "failed", {"error_code": code})
    db.commit()
    if job.status == "failed":
        post_job_callback(job, get_settings())


def _cleanup_job_files(storage, job: Job) -> None:
    for key in (job.input_storage_key, job.output_storage_key):
        if not key:
            continue
        try:
            storage.delete(key)
        except Exception:
            logger.warning("failed to delete temporary slicer object for job %s", job.job_id)
