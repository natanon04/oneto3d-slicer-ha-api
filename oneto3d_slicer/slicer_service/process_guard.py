"""Keep Orca and the STEP converter from starving the machine they share."""

from __future__ import annotations

import logging
import os
import signal
import subprocess
from pathlib import Path

logger = logging.getLogger(__name__)


def deprioritize(proc: subprocess.Popen) -> None:
    """Run the child at low priority and make it the first thing the kernel kills
    when memory runs out, rather than another service on the host."""
    try:
        os.setpriority(os.PRIO_PROCESS, proc.pid, 10)
        score = Path(f"/proc/{proc.pid}/oom_score_adj")
        if score.exists():
            score.write_text("1000")
    except OSError:
        logger.warning("could not lower the priority of process %s", proc.pid)


def group_rss_mb(pgid: int) -> float:
    """Resident memory of a process group. 0 where /proc does not exist (macOS)."""
    pages = 0
    for stat in Path("/proc").glob("[0-9]*/stat"):
        try:
            # The command name may contain spaces, so split after its closing bracket.
            fields = stat.read_text().rpartition(")")[2].split()
        except OSError:
            continue  # exited while we were reading
        if int(fields[2]) == pgid:
            pages += int(fields[21])
    return pages * os.sysconf("SC_PAGE_SIZE") / 1024 / 1024


def terminate_group(proc: subprocess.Popen) -> None:
    if proc.poll() is not None:
        return
    for sig, wait in ((signal.SIGTERM, 10), (signal.SIGKILL, None)):
        try:
            os.killpg(proc.pid, sig)
        except OSError:
            proc.kill()
        try:
            proc.wait(timeout=wait)
            return
        except subprocess.TimeoutExpired:
            continue
