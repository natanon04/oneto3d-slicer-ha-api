from __future__ import annotations

from pathlib import Path

from slicer_service.db.models import Job
from slicer_service.orca.probe import OrcaProbe


class UnsupportedEngineFlag(RuntimeError):
    def __init__(self, flag: str) -> None:
        super().__init__(f"orca binary does not advertise {flag}")
        self.flag = flag


def _require(probe: OrcaProbe, flag: str) -> None:
    if not probe.has_flag(flag):
        raise UnsupportedEngineFlag(flag)


def build_slice_argv(
    probe: OrcaProbe,
    job: Job,
    input_path: Path,
    printer_json: Path,
    material_json: Path,
    output_dir: Path,
    *,
    process_json: Path | None = None,
) -> list[str]:
    argv = [probe.binary, str(input_path)]

    if process_json is not None:
        load_settings = f"{process_json};{printer_json}"
    else:
        load_settings = str(printer_json)

    if probe.has_flag("--load-settings"):
        argv.extend(["--load-settings", load_settings])
    elif probe.has_flag("load-settings"):
        argv.extend(["--load-settings", load_settings])
    else:
        raise UnsupportedEngineFlag("--load-settings")

    if probe.has_flag("--load-filaments"):
        argv.extend(["--load-filaments", str(material_json)])
    else:
        raise UnsupportedEngineFlag("--load-filaments")

    _require(probe, "--layer-height")
    argv.append(f"--layer-height={job.layer_height}")

    _require(probe, "--sparse-infill-density")
    infill = int(job.infill) if float(job.infill).is_integer() else job.infill
    argv.append(f"--sparse-infill-density={infill}%")

    if job.auto_support:
        if probe.has_flag("--enable-support"):
            argv.append("--enable-support=1")
        else:
            raise UnsupportedEngineFlag("--enable-support")

    if job.auto_orient:
        _require(probe, "--orient")
        argv.append("--orient=1")

    if job.auto_arrange:
        _require(probe, "--arrange")
        argv.append("--arrange=1")

    _require(probe, "--slice")
    argv.append("--slice=0")

    if probe.has_flag("--outputdir"):
        argv.extend(["--outputdir", str(output_dir)])
    else:
        raise UnsupportedEngineFlag("--outputdir")

    return argv
