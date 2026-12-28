"""Resolve OrcaSlicer preset JSON paths from image build manifest."""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from slicer_service.config import Settings

logger = logging.getLogger(__name__)

DEFAULT_MANIFEST = Path("/opt/orcaslicer/preset-manifest.json")


@dataclass(frozen=True)
class OrcaPresetPaths:
    printer_json: Path
    process_json: Path
    filament_json: Path


def _manifest_path(settings: Settings) -> Path | None:
    raw = getattr(settings, "orca_preset_manifest", None) or ""
    if raw:
        return Path(raw)
    if DEFAULT_MANIFEST.is_file():
        return DEFAULT_MANIFEST
    return None


@lru_cache
def _load_manifest(path: str) -> dict:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def resolve_orca_preset_paths(
    settings: Settings,
    *,
    printer_profile: str,
    material_profile: str,
    layer_height: float,
) -> OrcaPresetPaths | None:
    """Return bundled Orca preset paths when manifest exists and matches."""
    manifest_file = _manifest_path(settings)
    if manifest_file is None:
        return None

    try:
        data = _load_manifest(str(manifest_file))
    except (OSError, json.JSONDecodeError) as exc:
        logger.warning("orca preset manifest unreadable: %s", exc)
        return None

    printers = data.get("printers") or {}
    materials = data.get("materials") or {}
    printer_entry = printers.get(printer_profile)
    material_entry = materials.get(material_profile)
    if not printer_entry or not material_entry:
        return None

    printer_path = Path(printer_entry["printer"])
    filament_path = Path(material_entry["filament"])
    layer_key = f"{layer_height:.2f}".rstrip("0").rstrip(".")
    processes = printer_entry.get("process_by_layer") or {}
    process_path = processes.get(layer_key) or processes.get(f"{layer_height}") or printer_entry.get("process_default")
    if not process_path:
        return None

    paths = OrcaPresetPaths(
        printer_json=printer_path,
        process_json=Path(process_path),
        filament_json=filament_path,
    )
    for p in (paths.printer_json, paths.process_json, paths.filament_json):
        if not p.is_file():
            logger.warning("orca preset path missing: %s", p)
            return None
    return paths
