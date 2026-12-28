from __future__ import annotations

import re
from pathlib import Path

_FILAMENT_G = re.compile(
    r"filament used \[g\]\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)",
    re.IGNORECASE,
)
_FILAMENT_G_ALT = re.compile(
    r"total filament used \[g\]\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)",
    re.IGNORECASE,
)
_FILAMENT_CM3 = re.compile(
    r"filament used \[cm3\]\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)",
    re.IGNORECASE,
)
_FILAMENT_MM = re.compile(
    r"filament used \[mm\]\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)",
    re.IGNORECASE,
)
_FILAMENT_DIAMETER = re.compile(r"filament_diameter:\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_FILAMENT_DENSITY = re.compile(r"filament_density:\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_TIME = re.compile(
    r"estimated printing time(?: \(normal mode\))?\s*[:=]\s*(?:([0-9]+)h\s*)?(?:([0-9]+)m\s*)?(?:([0-9]+)s)?",
    re.IGNORECASE,
)
_MODEL_PRINT_TIME = re.compile(
    r"model printing time:\s*(?:([0-9]+)h\s*)?(?:([0-9]+)m\s*)?(?:([0-9]+)s)",
    re.IGNORECASE,
)
_TOTAL_EST_TIME = re.compile(
    r"total estimated time:\s*(?:([0-9]+)h\s*)?(?:([0-9]+)m\s*)?(?:([0-9]+)s)",
    re.IGNORECASE,
)
_TIME_SECONDS = re.compile(r"estimated printing time[^\n]*?([0-9]+(?:\.[0-9]+)?)\s*s", re.IGNORECASE)
_LAYERS = re.compile(r"(?:total layers?|layer count)\s*[:=]\s*([0-9]+)", re.IGNORECASE)
_BB = re.compile(
    r"size\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)\s*x\s*([0-9]+(?:\.[0-9]+)?)\s*x\s*([0-9]+(?:\.[0-9]+)?)",
    re.IGNORECASE,
)
_MODEL_G = re.compile(r"filament used \[g\]\s*\(model\)\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)
_SUPPORT_G = re.compile(r"filament used \[g\]\s*\(support\)\s*[:=]\s*([0-9]+(?:\.[0-9]+)?)", re.IGNORECASE)


def _hours_to_seconds(h: str | None, m: str | None, s: str | None) -> int | None:
    if not any((h, m, s)):
        return None
    return int(h or 0) * 3600 + int(m or 0) * 60 + int(s or 0)


def _filament_grams_from_text(text: str) -> float | None:
    direct = _FILAMENT_G.search(text) or _FILAMENT_G_ALT.search(text)
    if direct:
        return float(direct.group(1))
    cm3 = _FILAMENT_CM3.search(text)
    if cm3:
        density_match = _FILAMENT_DENSITY.search(text)
        density = float(density_match.group(1)) if density_match else 0.0
        if density <= 0:
            raise ValueError("slicer output missing positive filament density")
        return float(cm3.group(1)) * density
    length_mm = _FILAMENT_MM.search(text)
    diameter = _FILAMENT_DIAMETER.search(text)
    if length_mm and diameter:
        d = float(diameter.group(1))
        length = float(length_mm.group(1))
        volume_cm3 = 3.141592653589793 * (d / 20.0) ** 2 * (length / 10.0)
        density_match = _FILAMENT_DENSITY.search(text)
        density = float(density_match.group(1)) if density_match else 0.0
        if density <= 0:
            raise ValueError("slicer output missing positive filament density")
        return volume_cm3 * density
    return None


_PER_PLATE_TOTALS = (
    "filament_used_g",
    "print_time_seconds",
    "model_filament_g",
    "support_filament_g",
)


def parse_slice_outputs(paths: list[Path], stdout: str = "") -> dict:
    plates = [path for path in paths if path.suffix == ".gcode"]
    if len(plates) < 2:
        return _parse_plate(paths, stdout)
    # Orca writes one g-code per plate when the objects do not fit on one.
    # stdout is left out: a number in it could stand in for a plate's own.
    results = [_parse_plate([path]) for path in plates]
    total = dict(results[0])
    # These describe a single plate, so they mean nothing for the whole job.
    total.pop("layer_count", None)
    total.pop("dimensions", None)
    for key in _PER_PLATE_TOTALS:
        values = [result[key] for result in results if key in result]
        if values:
            total[key] = round(sum(values), 4)
    if "model_filament_g" in total or "support_filament_g" in total:
        total["total_filament_g"] = total["filament_used_g"]
    return total


def _parse_plate(paths: list[Path], stdout: str = "") -> dict:
    text = stdout
    for path in paths:
        if path.is_file():
            text += "\n" + path.read_text(errors="ignore")
    filament_g = _filament_grams_from_text(text)
    time_match = _TIME.search(text) or _MODEL_PRINT_TIME.search(text) or _TOTAL_EST_TIME.search(text)
    time_s = _TIME_SECONDS.search(text)
    layers = _LAYERS.search(text)
    dims = _BB.search(text)
    if filament_g is None or (time_match is None and time_s is None):
        raise ValueError("slicer output missing filament used or print time")
    seconds = _hours_to_seconds(*(time_match.groups() if time_match else (None, None, None)))
    if seconds is None and time_s is not None:
        seconds = int(float(time_s.group(1)))
    if seconds is None:
        raise ValueError("slicer output missing print time")
    result: dict = {
        "filament_used_g": filament_g,
        "print_time_seconds": seconds,
    }
    if layers:
        result["layer_count"] = int(layers.group(1))
    if dims:
        result["dimensions"] = {
            "x": float(dims.group(1)),
            "y": float(dims.group(2)),
            "z": float(dims.group(3)),
        }
    model = _MODEL_G.search(text)
    support = _SUPPORT_G.search(text)
    if model:
        result["model_filament_g"] = float(model.group(1))
    if support:
        result["support_filament_g"] = float(support.group(1))
    if model or support:
        result["total_filament_g"] = result["filament_used_g"]
    return result


def find_output_files(output_dir: Path) -> list[Path]:
    if not output_dir.exists():
        return []
    files: list[Path] = []
    for pattern in ("*.gcode", "*.gcode.3mf", "*.3mf"):
        files.extend(output_dir.rglob(pattern))
    return files
