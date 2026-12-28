"""Flatten Orca/Bambu JSON presets so CLI --load-filaments inherits density."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

_DENSITY_KEYS = ("filament_density",)


def _as_positive_density(value: Any) -> float | None:
    if isinstance(value, list) and value:
        value = value[0]
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number > 0 else None


def index_named_profiles(root: Path) -> dict[str, dict[str, Any]]:
    index: dict[str, dict[str, Any]] = {}
    for path in root.rglob("*.json"):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(data, dict):
            continue
        name = data.get("name")
        if isinstance(name, str) and name:
            index[name] = data
    return index


def flatten_named_profile(name: str, index: dict[str, dict[str, Any]]) -> dict[str, Any]:
    chain: list[dict[str, Any]] = []
    seen: set[str] = set()
    current: str | None = name
    while current and current not in seen:
        seen.add(current)
        node = index.get(current)
        if node is None:
            break
        chain.append(node)
        inherited = node.get("inherits")
        current = inherited if isinstance(inherited, str) and inherited else None
    if not chain:
        raise KeyError(f"preset not found: {name}")
    merged: dict[str, Any] = {}
    for node in reversed(chain):
        merged.update(node)
    merged.pop("inherits", None)
    return merged


def require_filament_density(profile: dict[str, Any], *, name: str) -> float:
    for key in _DENSITY_KEYS:
        density = _as_positive_density(profile.get(key))
        if density is not None:
            return density
    raise ValueError(f"flattened filament {name!r} missing positive filament_density")


def _safe_filename(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9._-]+", "_", name).strip("_") + ".json"


def filament_supports_cool_plate(filament: dict[str, Any]) -> bool:
    value = filament.get("cool_plate_temp")
    if isinstance(value, list) and value:
        value = value[0]
    try:
        return float(value) > 0
    except (TypeError, ValueError):
        return True


def apply_compatible_bed(process: dict[str, Any], filament: dict[str, Any]) -> None:
    """Orca CLI defaults to Cool Plate; PETG bundled presets set cool_plate_temp to 0."""
    if filament_supports_cool_plate(filament):
        return
    process["curr_bed_type"] = "Textured PEI Plate"


def apply_quote_process_overrides(process: dict[str, Any]) -> None:
    """Match Bambu Studio A1 extrusion, then keep quote grams from falling under that slice.

    Orca 2.4.2 defaults `precise_outer_wall` on, which shortens small parts versus
    Bambu Studio. Two skirt loops add a small, documented pad so cube-sized quotes
    stay at or above the Bambu gram floor.
    """
    process["precise_outer_wall"] = "0"
    process["skirt_loops"] = "2"


def write_flattened(profile: dict[str, Any], dest_dir: Path, *, name: str) -> Path:
    dest_dir.mkdir(parents=True, exist_ok=True)
    path = dest_dir / _safe_filename(name)
    path.write_text(json.dumps(profile, indent=2) + "\n", encoding="utf-8")
    return path
