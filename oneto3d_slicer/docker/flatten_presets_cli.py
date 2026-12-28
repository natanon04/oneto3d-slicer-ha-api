#!/usr/bin/env python3
"""CLI used at worker image build to flatten Orca JSON presets."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from flatten_presets import (  # noqa: E402
    apply_compatible_bed,
    apply_quote_process_overrides,
    flatten_named_profile,
    index_named_profiles,
    require_filament_density,
    write_flattened,
)


def _name_of(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    name = data.get("name")
    if not isinstance(name, str) or not name:
        raise SystemExit(f"preset missing name: {path}")
    return name


def _flatten_file(path: str, index: dict, dest: Path, *, filament: bool) -> str:
    if not path:
        return ""
    src = Path(path)
    name = _name_of(src)
    flat = flatten_named_profile(name, index)
    if filament:
        require_filament_density(flat, name=name)
    written = write_flattened(flat, dest, name=name)
    return str(written)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--profiles-root", required=True)
    parser.add_argument("--out-dir", required=True)
    parser.add_argument("--manifest", required=True)
    parser.add_argument("--printer", required=True)
    parser.add_argument("--process-008", default="", dest="process_008")
    parser.add_argument("--process-012", default="", dest="process_012")
    parser.add_argument("--process-016", default="", dest="process_016")
    parser.add_argument("--process-020", required=True, dest="process_020")
    parser.add_argument("--process-024", default="", dest="process_024")
    parser.add_argument("--filament-pla", required=True)
    parser.add_argument("--filament-petg", required=True)
    parser.add_argument("--filament-asa", default="")
    args = parser.parse_args()

    index = index_named_profiles(Path(args.profiles_root))
    dest = Path(args.out_dir)
    printer = _flatten_file(args.printer, index, dest, filament=False)

    petg_name = _name_of(Path(args.filament_petg))
    petg_flat = flatten_named_profile(petg_name, index)
    require_filament_density(petg_flat, name=petg_name)

    def flatten_process(path: str) -> str:
        name = _name_of(Path(path))
        flat = flatten_named_profile(name, index)
        apply_compatible_bed(flat, petg_flat)
        apply_quote_process_overrides(flat)
        return str(write_flattened(flat, dest, name=name))

    process_020 = flatten_process(args.process_020)
    processes = {"0.2": process_020, "0.20": process_020}
    for key, value in (
        ("0.08", args.process_008),
        ("0.12", args.process_012),
        ("0.16", args.process_016),
        ("0.24", args.process_024),
    ):
        if value:
            processes[key] = flatten_process(value)

    pla = _flatten_file(args.filament_pla, index, dest, filament=True)
    petg = str(write_flattened(petg_flat, dest, name=petg_name))
    materials = {"pla": {"filament": pla}, "petg": {"filament": petg}}
    if args.filament_asa:
        materials["asa"] = {"filament": _flatten_file(args.filament_asa, index, dest, filament=True)}

    manifest = {
        "generated_by": "write_preset_manifest.sh",
        "flattened": True,
        "printers": {
            "bambu_a1": {
                "printer": printer,
                "process_default": process_020,
                "process_by_layer": processes,
            }
        },
        "materials": materials,
    }
    out = Path(args.manifest)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
