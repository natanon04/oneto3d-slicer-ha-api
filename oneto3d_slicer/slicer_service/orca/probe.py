from __future__ import annotations

import re
import shutil
import subprocess
from dataclasses import dataclass


# Orca CLI mode accepts many print settings as --key=value even when `orca-slicer -h`
# only lists action flags (verified on v2.4.2 Ubuntu 24.04 AppImage).
_IMPLIED_RUNTIME_FLAGS = frozenset(
    {
        "--layer-height",
        "--sparse-infill-density",
        "--enable-support",
    }
)


@dataclass(frozen=True)
class OrcaProbe:
    binary: str
    help_text: str
    version: str | None

    def has_flag(self, flag: str) -> bool:
        token = flag if flag.startswith("-") else f"--{flag}"
        if token in _IMPLIED_RUNTIME_FLAGS:
            return True
        return token in self.help_text or token.replace("_", "-") in self.help_text


def _orca_cli_prefix() -> list[str]:
    if shutil.which("orca-headless"):
        return ["orca-headless"]
    if shutil.which("xvfb-run"):
        return ["xvfb-run", "-a"]
    return []


def wrap_orca_argv(argv: list[str]) -> list[str]:
    prefix = _orca_cli_prefix()
    if not prefix:
        return argv
    return [*prefix, *argv]


def probe_orca(binary: str, timeout: int = 30) -> OrcaProbe:
    completed = subprocess.run(
        [*_orca_cli_prefix(), binary, "-h"],
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )
    text = f"{completed.stdout}\n{completed.stderr}"
    version = None
    match = re.search(r"OrcaSlicer[- ]?([0-9][0-9.\-a-zA-Z]*)", text)
    if match:
        version = match.group(1)
    return OrcaProbe(binary=binary, help_text=text, version=version)
